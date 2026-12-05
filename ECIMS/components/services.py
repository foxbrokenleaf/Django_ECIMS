"""元件库存服务：把「写流水 + 同步冗余库存」收敛到一处。

网页视图、移动端 API 等任何入口登记库存变动时都调用
``register_stock_movement``，避免各处重复实现事务、锁行与库存校验逻辑。
"""

from django.db import IntegrityError, transaction

from .models import Category, Component, StockRecord

MAX_BULK_CATEGORIES = 200
MAX_CATEGORY_PATH_DEPTH = 20


def normalize_category_path(path):
    return "/".join(
        part.strip() for part in str(path or "").strip().replace("\\", "/").split("/")
        if part.strip()
    )


def find_category_by_path(path):
    """按完整路径查找启用品类（不自动创建）。"""
    normalized = normalize_category_path(path)
    if not normalized:
        return None
    for category in Category.objects.filter(is_active=True):
        if category.full_path == normalized:
            return category
    return None


def resolve_category_path(path):
    """按 ``无源元件/二极管/发光二极管`` 查找或创建完整品类路径。

    已存在的同名品类会复用；历史软删除的品类会重新启用。
    """
    normalized = normalize_category_path(path)
    parts = [part for part in normalized.split("/") if part]
    if not parts:
        raise ValueError("请选择或输入品类。")
    if len(parts) > MAX_CATEGORY_PATH_DEPTH:
        raise ValueError(f"品类层级不能超过 {MAX_CATEGORY_PATH_DEPTH} 级。")

    parent = None
    for name in parts:
        if len(name) > 100:
            raise ValueError("单个品类名称不能超过 100 个字符。")
        category, _created = Category.objects.get_or_create(
            parent=parent, name=name,
        )
        if not category.is_active:
            category.is_active = True
            category.save(update_fields=["is_active", "updated_at"])
        parent = category
    return parent


class InsufficientStock(Exception):
    """库存不足以完成本次变动。"""

    def __init__(self, component, delta):
        self.component = component
        self.delta = delta
        super().__init__(
            f"库存不足：当前 {component.stock_quantity} {component.unit}，"
            f"本次变动 {delta}。"
        )


def create_component_from_form(form, user):
    """保存新增元件表单；初始入库数量 > 0 时同步写一条入库流水。"""
    with transaction.atomic():
        component = form.save(commit=False)
        component.created_by = user
        component.save()

        initial_stock = form.cleaned_data.get("initial_stock") or 0
        if initial_stock:
            StockRecord.objects.create(
                component=component,
                record_type=StockRecord.RecordType.IN,
                quantity=initial_stock,
                quantity_after=initial_stock,
                unit_price=component.reference_price,
                batch_number=component.batch_number,
                storage_location=component.storage_location,
                remark="新增元件初始入库",
                operator=user,
            )
            component.stock_quantity = initial_stock
            component.save(update_fields=["stock_quantity", "updated_at"])
    return component


def bulk_create_categories(parent, names):
    """在指定品类下批量创建子品类（同名跳过，单条失败不影响其它条）。"""
    normalized = []
    seen = set()
    for raw in names:
        name = str(raw or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        normalized.append(name)

    if len(normalized) > MAX_BULK_CATEGORIES:
        raise ValueError(
            f"单次最多创建 {MAX_BULK_CATEGORIES} 个品类，当前 {len(normalized)} 个。"
        )

    existing = set(
        Category.objects.filter(parent=parent, name__in=normalized)
        .values_list("name", flat=True)
    )
    created = []
    skipped = []
    errors = []

    for name in normalized:
        if name in existing:
            skipped.append(name)
            continue
        if len(name) > 100:
            errors.append({"name": name, "message": "品类名称不能超过 100 个字符。"})
            continue
        try:
            created.append(Category.objects.create(name=name, parent=parent))
            existing.add(name)
        except IntegrityError:
            errors.append({"name": name, "message": "同名品类已存在。"})

    return {
        "total": len(normalized),
        "created": created,
        "skipped": skipped,
        "errors": errors,
    }


def register_stock_movement(
    component,
    *,
    record_type,
    signed_quantity,
    unit_price=0,
    batch_number="",
    storage_location="",
    remark="",
    operator=None,
    source_type="",
    source_id=None,
):
    """在事务中登记一笔库存流水，返回 ``(record, locked_component)``。

    ``signed_quantity`` 为带符号变动量：入库/退料为正，出库为负，盘点调整
    可正可负。库存不足时抛出 ``InsufficientStock``，整个事务回滚。
    """
    with transaction.atomic():
        locked = Component.objects.select_for_update().get(pk=component.pk)
        quantity_after = locked.stock_quantity + signed_quantity
        if quantity_after < 0:
            raise InsufficientStock(locked, signed_quantity)

        record = StockRecord.objects.create(
            component=locked,
            record_type=record_type,
            quantity=signed_quantity,
            quantity_after=quantity_after,
            unit_price=unit_price or 0,
            batch_number=batch_number,
            storage_location=storage_location,
            remark=remark,
            operator=operator,
            source_type=source_type,
            source_id=source_id,
        )
        locked.stock_quantity = quantity_after
        locked.save(update_fields=["stock_quantity", "updated_at"])

    return record, locked
