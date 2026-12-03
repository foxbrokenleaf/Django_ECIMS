"""元件库存服务：把「写流水 + 同步冗余库存」收敛到一处。

网页视图、移动端 API 等任何入口登记库存变动时都调用
``register_stock_movement``，避免各处重复实现事务、锁行与库存校验逻辑。
"""

from django.db import transaction

from .models import Component, StockRecord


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
