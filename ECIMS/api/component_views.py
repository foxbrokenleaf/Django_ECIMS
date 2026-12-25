"""API：品类、元件与库存相关接口。"""

import json
import uuid

from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import F
from django.db.models.deletion import ProtectedError
from django.views.decorators.csrf import csrf_exempt

from accounts.roles import is_warehouse_admin
from components.forms import ComponentForm, StockAdjustForm
from components.importers import (
    ImportFileError,
    build_import_template,
    import_components,
    xlsx_response as import_template_response,
)
from components.models import (
    Category,
    Component,
    category_subtree_ids,
    component_keyword_q,
)
from components.services import (
    InsufficientStock,
    bulk_create_categories,
    create_component_from_form,
    register_stock_movement,
)

from .auth import api_auth_required
from .serializers import (
    category_payload,
    component_payload,
    stock_record_payload,
)
from .utils import (
    api_methods,
    error_response,
    forbidden_response,
    json_response,
    paginated,
    parse_body,
    requested_page_size,
    validation_error_response,
)

COMPONENT_WRITE_FIELDS = (
    "name", "model_number", "category", "category_path", "manufacturer", "description",
    "package", "mount_type", "value", "tolerance",
    "voltage_rating", "power_rating", "extra_specs",
    "safety_stock", "unit", "storage_location", "batch_number",
    "reference_price", "supplier", "is_active",
)


# ------------------------------------------------------------------ 通用


def _get_component(pk):
    return (
        Component.objects.select_related("category", "created_by")
        .filter(pk=pk)
        .first()
    )


def _get_category(pk):
    return Category.objects.select_related("parent").filter(pk=pk).first()


def _truthy(value):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "on", "yes")
    return bool(value)


def _component_form_data(request, instance=None):
    """把 JSON/表单请求转成 ComponentForm 需要的数据。

    - 新增：未提供的可选字段用默认值补齐；
    - 编辑：先取当前值，再用请求里的字段覆盖，避免 PATCH 把未提交字段清空。
    """
    payload = parse_body(request)
    if payload is None:
        return None

    if instance is not None:
        data = {
            "name": instance.name,
            "model_number": instance.model_number,
            "category": instance.category_id or "",
            "category_path": "",
            "manufacturer": instance.manufacturer,
            "description": instance.description,
            "package": instance.package,
            "mount_type": instance.mount_type,
            "value": instance.value,
            "tolerance": instance.tolerance,
            "voltage_rating": instance.voltage_rating,
            "power_rating": instance.power_rating,
            "extra_specs": json.dumps(
                instance.extra_specs or {}, ensure_ascii=False,
            ),
            "safety_stock": instance.safety_stock,
            "unit": instance.unit,
            "storage_location": instance.storage_location,
            "batch_number": instance.batch_number,
            "reference_price": str(instance.reference_price),
            "supplier": instance.supplier,
            "is_active": instance.is_active,
        }
    else:
        data = {
            "uid": "",
            "name": "",
            "model_number": "",
            "category": "",
            "category_path": "",
            "manufacturer": "",
            "description": "",
            "package": "",
            "mount_type": Component.MountType.SMD,
            "value": "",
            "tolerance": "",
            "voltage_rating": "",
            "power_rating": "",
            "extra_specs": "{}",
            "safety_stock": 0,
            "unit": "个",
            "storage_location": "",
            "batch_number": "",
            "reference_price": "0.0000",
            "supplier": "",
            "is_active": True,
            "initial_stock": 0,
        }

    for field in COMPONENT_WRITE_FIELDS:
        if field in payload:
            data[field] = payload[field]

    if instance is None and "initial_stock" in payload:
        data["initial_stock"] = payload["initial_stock"]
    if instance is None and "uid" in payload:
        data["uid"] = payload.get("uid") or ""

    if not isinstance(data.get("extra_specs"), str):
        data["extra_specs"] = json.dumps(
            data.get("extra_specs") or {}, ensure_ascii=False,
        )
    data["is_active"] = "on" if _truthy(data.get("is_active")) else ""

    return data


# ------------------------------------------------------------------ 品类


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def category_list(request):
    """启用中的品类列表（扁平结构，含 parent_id 与 full_path）。"""
    qs = Category.objects.filter(is_active=True)
    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(name__icontains=keyword)

    results = [category_payload(category) for category in qs]
    return json_response({"count": len(results), "results": results})


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def category_detail(request, pk):
    category = _get_category(pk)
    if category is None:
        return error_response("品类不存在。", 404, "not_found")

    payload = category_payload(category)
    payload["children"] = [
        category_payload(child)
        for child in category.children.filter(is_active=True)
    ]
    payload["components"] = [
        component_payload(component, request=request)
        for component in category.components.filter(is_active=True)[:20]
    ]
    return json_response(payload)


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def category_create(request):
    """新增品类（仓库管理员）。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以新增品类。")

    payload = parse_body(request)
    if payload is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    name = (payload.get("name") or "").strip()
    if not name:
        return error_response("品类名称不能为空。", 400, "validation_error")

    parent = _resolve_parent(payload.get("parent"), category=None)
    if parent is _INVALID:
        return error_response("上级品类不存在。", 400, "invalid_parent")

    try:
        category = Category.objects.create(
            name=name,
            parent=parent,
            description=(payload.get("description") or ""),
        )
    except IntegrityError:
        return error_response("品类名称已存在。", 400, "duplicate_category")

    return json_response(category_payload(category), status=201)


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def category_bulk_create(request):
    """在指定品类下批量创建子品类（仓库管理员）。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以批量新增品类。")

    payload = parse_body(request)
    if payload is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    parent = _resolve_parent(payload.get("parent"), category=None)
    if parent is _INVALID:
        return error_response("上级品类不存在。", 400, "invalid_parent")

    names = payload.get("names") or payload.get("name_list") or []
    if isinstance(names, str):
        names = names.splitlines()
    if not isinstance(names, (list, tuple)) or not any(
        str(name).strip() for name in names
    ):
        return error_response("请提供 names 数组。", 400, "no_names")

    try:
        result = bulk_create_categories(parent, names)
    except ValueError as exc:
        return error_response(str(exc), 400, "too_many")

    return json_response({
        "total": result["total"],
        "created": [category_payload(item) for item in result["created"]],
        "skipped": result["skipped"],
        "errors": result["errors"],
    })


@csrf_exempt
@api_methods(["POST", "PUT", "PATCH"])
@api_auth_required
def category_edit(request, pk):
    """编辑品类（支持部分字段）。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以编辑品类。")
    category = _get_category(pk)
    if category is None:
        return error_response("品类不存在。", 404, "not_found")

    payload = parse_body(request)
    if payload is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    if "name" in payload:
        name = (payload.get("name") or "").strip()
        if not name:
            return error_response("品类名称不能为空。", 400, "validation_error")
        category.name = name

    if "description" in payload:
        category.description = payload.get("description") or ""

    if "parent" in payload:
        parent = _resolve_parent(payload.get("parent"), category=category)
        if parent is _INVALID:
            return error_response(
                "上级品类不存在或会形成循环。", 400, "invalid_parent",
            )
        category.parent = parent

    try:
        category.save()
    except IntegrityError:
        return error_response("品类名称已存在。", 400, "duplicate_category")

    return json_response(category_payload(category))


@csrf_exempt
@api_methods(["POST", "DELETE"])
@api_auth_required
def category_delete(request, pk):
    """删除品类（硬删除，必须先清空子品类和元件）。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以删除品类。")
    category = _get_category(pk)
    if category is None:
        return error_response("品类不存在。", 404, "not_found")

    if category.children.exists():
        return error_response(
            "该品类下还有子品类，请先删除子品类。",
            409,
            "category_not_empty",
        )
    if category.components.exists():
        return error_response(
            "该品类下还有元件，请先移动或删除元件。",
            409,
            "category_not_empty",
        )

    try:
        category.delete()
    except ProtectedError:
        return error_response("该品类仍被引用，无法删除。", 409, "category_not_empty")
    return json_response({"detail": "品类已删除。", "id": pk})


_INVALID = object()


def _resolve_parent(value, category):
    """解析 parent 字段：空值表示顶层；非法或循环返回 _INVALID。"""
    if value in (None, "", 0):
        return None
    try:
        parent_id = int(value)
    except (TypeError, ValueError):
        return _INVALID

    if category is not None:
        # 不能把自己或自己的子孙设为上级
        if parent_id in category_subtree_ids(category.pk):
            return _INVALID
    parent = Category.objects.filter(pk=parent_id).first()
    return parent if parent is not None else _INVALID


# ------------------------------------------------------------------ 元件


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def component_list(request):
    """元件列表：支持关键词（含 UUID）、品类树、安装方式、低库存筛选。"""
    qs = Component.objects.select_related(
        "category", "category__parent", "category__parent__parent",
    ).filter(is_active=True)

    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(component_keyword_q(keyword))

    category_id = (request.GET.get("category") or "").strip()
    if category_id.isdigit():
        qs = qs.filter(category_id__in=category_subtree_ids(int(category_id)))

    mount_type = (request.GET.get("mount_type") or "").strip()
    if mount_type in Component.MountType.values:
        qs = qs.filter(mount_type=mount_type)

    if request.GET.get("low_stock") == "1":
        qs = qs.filter(stock_quantity__lte=F("safety_stock"))
    if request.GET.get("has_stock") == "1":
        qs = qs.filter(stock_quantity__gt=0)

    paginator = Paginator(qs, requested_page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return json_response(paginated(
        paginator,
        page_obj,
        [component_payload(item, request=request) for item in page_obj],
    ))


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def component_create(request):
    """新增元件（仓库管理员）；支持 JSON 或 multipart 上传附件。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以新增元件。")

    data = _component_form_data(request)
    if data is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    form = ComponentForm(data, request.FILES or None)
    if not form.is_valid():
        return validation_error_response(form)

    component = create_component_from_form(form, request.user)
    return json_response(
        component_payload(component, request=request, include_records=True),
        status=201,
    )


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def component_import(request):
    """批量导入元件（multipart 上传 file，仅仓库管理员）。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以批量导入元件。")

    uploaded = request.FILES.get("file")
    if uploaded is None:
        return error_response("请上传 file 字段（.xlsx/.csv）。", 400, "missing_file")

    try:
        result = import_components(uploaded, request.user)
    except ImportFileError as exc:
        return error_response(str(exc), 400, "invalid_file")
    return json_response(result)


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def component_import_template(request):
    """下载批量导入模板（xlsx，仅仓库管理员）。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以下载导入模板。")
    return import_template_response(build_import_template())


@csrf_exempt
@api_methods(["POST", "DELETE"])
@api_auth_required
def component_bulk_delete(request):
    """批量删除元件（支持单个或多个 ID）。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以批量删除元件。")
    payload = parse_body(request) or {}
    raw_ids = payload.get("ids") or payload.get("component_ids") or []
    if isinstance(raw_ids, (int, str)):
        raw_ids = [raw_ids]

    ids = []
    for value in raw_ids:
        try:
            ids.append(int(value))
        except (TypeError, ValueError):
            continue
    if not ids:
        return error_response("请提供 ids / component_ids 数组。", 400, "no_ids")

    deleted = 0
    protected = []
    for component in Component.objects.filter(pk__in=ids):
        try:
            component.delete()
        except ProtectedError:
            protected.append({
                "id": component.pk,
                "model_number": component.model_number,
            })
        else:
            deleted += 1
    return json_response({
        "detail": f"已删除 {deleted} 个元件。",
        "deleted": deleted,
        "protected": protected,
        "requested": len(ids),
    })


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def component_detail(request, pk):
    """元件详情：包含最近 20 条库存流水。"""
    component = _get_component(pk)
    if component is None:
        return error_response("元件不存在。", 404, "not_found")
    return json_response(component_payload(
        component, request=request, include_records=True,
    ))


@csrf_exempt
@api_methods(["POST", "PUT", "PATCH"])
@api_auth_required
def component_edit(request, pk):
    """编辑元件；未提交的字段保持原值。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以编辑元件。")
    component = _get_component(pk)
    if component is None:
        return error_response("元件不存在。", 404, "not_found")

    data = _component_form_data(request, instance=component)
    if data is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    form = ComponentForm(data, request.FILES or None, instance=component)
    if not form.is_valid():
        return validation_error_response(form)

    form.save()
    component.refresh_from_db()
    return json_response(component_payload(
        component, request=request, include_records=True,
    ))


@csrf_exempt
@api_methods(["POST", "DELETE"])
@api_auth_required
def component_delete(request, pk):
    """删除元件（直接从数据库移除，历史流水级联删除）。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以删除元件。")
    component = _get_component(pk)
    if component is None:
        return error_response("元件不存在。", 404, "not_found")

    model_number = component.model_number
    try:
        component.delete()
    except ProtectedError:
        return error_response(
            f"元件「{model_number}」已被申请单引用，无法删除。",
            409,
            "protected",
        )

    return json_response({
        "detail": "元件已从数据库删除。",
        "id": pk,
        "model_number": model_number,
    })


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def component_by_uid(request, uid):
    """按 UUID 查询元件，供手机扫标签二维码后直接调用。"""
    try:
        uid = uuid.UUID(uid)
    except (AttributeError, TypeError, ValueError):
        return error_response("UID 格式不正确，应为标准 UUID。", 400, "invalid_uid")

    component = (
        Component.objects.select_related("category", "created_by")
        .filter(uid=uid)
        .first()
    )
    if component is None:
        return error_response("元件不存在。", 404, "not_found")
    return json_response(component_payload(
        component, request=request, include_records=True,
    ))


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def component_stock_records(request, pk):
    """元件库存流水，分页返回。"""
    component = _get_component(pk)
    if component is None:
        return error_response("元件不存在。", 404, "not_found")

    qs = component.stock_records.select_related("operator")
    paginator = Paginator(qs, requested_page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return json_response(paginated(
        paginator, page_obj,
        [stock_record_payload(record) for record in page_obj],
    ))


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def component_stock(request, pk):
    """登记一笔出入库/盘点流水（与网页端规则一致）。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以登记库存变动。")
    component = _get_component(pk)
    if component is None:
        return error_response("元件不存在。", 404, "not_found")

    data = parse_body(request)
    if data is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    form = StockAdjustForm(data=data, component=component)
    if not form.is_valid():
        return validation_error_response(form)

    try:
        record, locked = register_stock_movement(
            component,
            record_type=form.cleaned_data["record_type"],
            signed_quantity=form.signed_quantity(),
            unit_price=form.cleaned_data.get("unit_price") or 0,
            batch_number=form.cleaned_data.get("batch_number", ""),
            storage_location=form.cleaned_data.get("storage_location", ""),
            remark=form.cleaned_data.get("remark", ""),
            operator=request.user,
        )
    except InsufficientStock as exc:
        return json_response({
            "detail": str(exc),
            "code": "insufficient_stock",
            "stock_quantity": exc.component.stock_quantity,
            "delta": exc.delta,
        }, status=400)

    return json_response({
        "detail": "库存变动已登记。",
        "component": component_payload(locked, request=request),
        "record": stock_record_payload(record),
    }, status=201)
