"""API：标签模板、打印、预览与导出接口。"""

import uuid

from django.core.paginator import Paginator
from django.views.decorators.csrf import csrf_exempt

from components.models import Component
from labels.exports import (
    build_component_workbook,
    build_print_record_workbook,
    export_filename,
    xlsx_response,
)
from labels.forms import LabelPrintSettingsForm, LabelTemplateForm
from labels.models import LabelPrintRecord, LabelTemplate
from labels.queries import filter_components, filter_print_records
from labels.services import (
    MAX_LABELS,
    build_label_layout,
    list_printers,
    print_labels,
)

from .auth import api_auth_required
from .serializers import (
    component_payload,
    label_print_record_payload,
    label_template_payload,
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

TEMPLATE_WRITE_FIELDS = (
    "name", "description", "width_mm", "height_mm", "font_name",
    "margin_mm", "line_spacing_mm", "font_scale",
    "include_qr", "qr_content", "qr_size_mm", "qr_position",
    "gap_type", "gap_mm",
    "show_value", "show_package", "show_stock", "show_location",
    "show_batch", "show_manufacturer", "show_category",
    "default_copies", "is_default", "is_active",
)


def _get_template(pk):
    return LabelTemplate.objects.filter(pk=pk).first()


def _template_form_data(request, instance=None):
    """把 API 请求转成 LabelTemplateForm 数据；编辑时用当前值兜底。"""
    payload = parse_body(request)
    if payload is None:
        return None

    if instance is not None:
        data = {
            "name": instance.name,
            "description": instance.description,
            "width_mm": str(instance.width_mm),
            "height_mm": str(instance.height_mm),
            "font_name": instance.font_name,
            "margin_mm": str(instance.margin_mm),
            "line_spacing_mm": str(instance.line_spacing_mm),
            "font_scale": str(instance.font_scale),
            "include_qr": instance.include_qr,
            "qr_content": instance.qr_content,
            "qr_size_mm": str(instance.qr_size_mm),
            "qr_position": instance.qr_position,
            "gap_type": instance.gap_type,
            "gap_mm": str(instance.gap_mm),
            "show_value": instance.show_value,
            "show_package": instance.show_package,
            "show_stock": instance.show_stock,
            "show_location": instance.show_location,
            "show_batch": instance.show_batch,
            "show_manufacturer": instance.show_manufacturer,
            "show_category": instance.show_category,
            "default_copies": instance.default_copies,
            "is_default": instance.is_default,
            "is_active": instance.is_active,
        }
    else:
        data = {
            "name": "",
            "description": "",
            "width_mm": "40.0",
            "height_mm": "30.0",
            "font_name": "黑体",
            "margin_mm": "1.8",
            "line_spacing_mm": "0.5",
            "font_scale": "1.0",
            "include_qr": True,
            "qr_content": LabelTemplate.QrContent.UID,
            "qr_size_mm": "0.0",
            "qr_position": LabelTemplate.QrPosition.BOTTOM_RIGHT,
            "gap_type": LabelTemplate.GapType.UNSET,
            "gap_mm": "0.0",
            "show_value": True,
            "show_package": True,
            "show_stock": True,
            "show_location": True,
            "show_batch": True,
            "show_manufacturer": False,
            "show_category": False,
            "default_copies": 1,
            "is_default": False,
            "is_active": True,
        }

    for field in TEMPLATE_WRITE_FIELDS:
        if field in payload:
            data[field] = payload[field]
    return data


# ------------------------------------------------------------------ 打印机


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def printer_list(request):
    """检测打印助手并返回打印机列表。"""
    return json_response(list_printers())


# ------------------------------------------------------------------ 标签模板


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def template_list(request):
    qs = LabelTemplate.objects.all()
    if request.GET.get("active") == "1":
        qs = qs.filter(is_active=True)
    return json_response({
        "count": qs.count(),
        "results": [label_template_payload(template) for template in qs],
    })


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def template_detail(request, pk):
    template = _get_template(pk)
    if template is None:
        return error_response("标签模板不存在。", 404, "not_found")
    return json_response(label_template_payload(template))


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def template_create(request):
    """新建标签模板（超级用户，与网页端一致）。"""
    if not request.user.is_superuser:
        return forbidden_response("只有超级用户可以新增标签模板。")

    data = _template_form_data(request)
    if data is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    form = LabelTemplateForm(data)
    if not form.is_valid():
        return validation_error_response(form)

    template = form.save()
    return json_response(label_template_payload(template), status=201)


@csrf_exempt
@api_methods(["POST", "PUT", "PATCH"])
@api_auth_required
def template_edit(request, pk):
    """编辑标签模板（支持部分字段）。"""
    if not request.user.is_superuser:
        return forbidden_response("只有超级用户可以修改标签模板。")

    template = _get_template(pk)
    if template is None:
        return error_response("标签模板不存在。", 404, "not_found")

    data = _template_form_data(request, instance=template)
    if data is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    form = LabelTemplateForm(data, instance=template)
    if not form.is_valid():
        return validation_error_response(form)

    template = form.save()
    return json_response(label_template_payload(template))


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def template_toggle(request, pk):
    """启用/停用标签模板（超级用户）。"""
    if not request.user.is_superuser:
        return forbidden_response("只有超级用户可以启用或停用标签模板。")

    template = _get_template(pk)
    if template is None:
        return error_response("标签模板不存在。", 404, "not_found")

    template.is_active = not template.is_active
    if not template.is_active:
        template.is_default = False
    template.save(update_fields=["is_active", "is_default", "updated_at"])
    return json_response({
        "detail": "标签模板已启用。" if template.is_active else "标签模板已停用。",
        "template": label_template_payload(template),
    })


# ------------------------------------------------------------------ 打印


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def label_print(request):
    """提交标签打印（与网页端相同的校验与落库逻辑）。"""
    payload = parse_body(request)
    if payload is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    raw_ids = (
        payload.get("components")
        or payload.get("component_ids")
        or payload.get("component")
    )
    if isinstance(raw_ids, (int, str)):
        raw_ids = [raw_ids]
    if not isinstance(raw_ids, (list, tuple)):
        raw_ids = []
    component_ids = []
    for value in raw_ids:
        try:
            component_ids.append(int(value))
        except (TypeError, ValueError):
            continue
    if not component_ids:
        return error_response("请先选择需要打印标签的元件。", 400, "no_components")

    order = {pk: index for index, pk in enumerate(component_ids)}
    components = sorted(
        Component.objects.filter(
            pk__in=component_ids, is_active=True,
        ).select_related("category"),
        key=lambda component: order.get(component.pk, 0),
    )
    if not components:
        return error_response(
            "所选元件不存在或已停用，请刷新后重试。", 400, "no_components",
        )

    printer_info = list_printers()
    if not printer_info["service_available"]:
        return error_response(
            printer_info["error"] or "打印服务不可用。",
            503,
            "printer_unavailable",
        )
    if not printer_info["printers"]:
        return error_response(
            "未检测到可用打印机，请检查打印机连接与驱动。",
            400,
            "no_printer",
        )

    form = LabelPrintSettingsForm({
        "template": payload.get("template") or payload.get("template_id"),
        "copies": payload.get("copies", 1),
        "printer": payload.get("printer", ""),
    }, printers=printer_info["printers"])
    if not form.is_valid():
        return validation_error_response(form)

    template = form.cleaned_data["template"]
    copies = form.cleaned_data["copies"]
    printer_key = form.cleaned_data.get("printer") or ""

    label_count = len(components) * copies
    if label_count > MAX_LABELS:
        return error_response(
            f"单次最多打印 {MAX_LABELS} 张标签，当前为 {label_count} 张。",
            400,
            "too_many_labels",
        )

    result = print_labels(
        components, template, copies=copies, printer_key=printer_key,
    )
    status = (
        LabelPrintRecord.Status.SUCCESS if result["ok"]
        else LabelPrintRecord.Status.FAILED
    )
    printer_name = result.get("printer_name") or printer_info["default_printer_name"]
    batch_id = uuid.uuid4()
    records = LabelPrintRecord.objects.bulk_create([
        LabelPrintRecord(
            batch_id=batch_id,
            component=component,
            component_name=component.name,
            component_model=component.model_number,
            component_uid=component.uid,
            template=template,
            template_name=template.name,
            copies=copies,
            printer_name=printer_name,
            status=status,
            message=result["message"],
            operator=request.user,
        )
        for component in components
    ])

    return json_response({
        "ok": result["ok"],
        "message": result["message"],
        "printer_name": printer_name,
        "label_count": label_count,
        "batch_id": str(batch_id),
        "records": [label_print_record_payload(record) for record in records],
    })


# ------------------------------------------------------------------ 打印历史 / 预览 / 导出


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def label_history(request):
    """打印历史：普通用户只看自己的，管理员看全部。"""
    qs, filters = filter_print_records(request)
    paginator = Paginator(qs, requested_page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return json_response({
        **paginated(
            paginator, page_obj,
            [label_print_record_payload(record) for record in page_obj],
        ),
        "filters": filters,
        "statuses": [
            {"value": value, "label": label}
            for value, label in LabelPrintRecord.Status.choices
        ],
    })


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def label_preview(request, pk):
    """标签预览数据，版面与真实打印完全一致。"""
    component = (
        Component.objects.select_related(
            "category", "category__parent", "category__parent__parent",
        ).filter(pk=pk).first()
    )
    if component is None:
        return error_response("元件不存在。", 404, "not_found")

    template = None
    template_id = (request.GET.get("template") or "").strip()
    if template_id.isdigit():
        template = LabelTemplate.objects.filter(
            pk=template_id, is_active=True,
        ).first()
    if template is None:
        template = LabelTemplate.get_default()

    layout = build_label_layout(component, template) if template else None
    return json_response({
        "component": component_payload(component, request=request),
        "template": label_template_payload(template) if template else None,
        "layout": layout,
    })


def _export_components(request):
    ids = []
    for raw in request.GET.getlist("ids"):
        for value in str(raw).split(","):
            if value.strip().isdigit():
                ids.append(int(value.strip()))
    if ids:
        order = {pk: index for index, pk in enumerate(ids)}
        components = sorted(
            Component.objects.filter(
                pk__in=ids, is_active=True,
            ).select_related("category"),
            key=lambda component: order.get(component.pk, 0),
        )
    else:
        components, _ = filter_components(request)

    dual = (request.GET.get("layout") or "").strip() == "dual"
    workbook = build_component_workbook(components, dual=dual)
    prefix = "元件标签清单-双联" if dual else "元件标签清单"
    return xlsx_response(workbook, export_filename(prefix))


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def label_export_components(request):
    """按当前筛选条件导出元件标签清单（xlsx，不受分页限制）。"""
    return _export_components(request)


def _export_history(request):
    qs, _ = filter_print_records(request)
    dual = (request.GET.get("layout") or "").strip() == "dual"
    workbook = build_print_record_workbook(qs, dual=dual)
    prefix = "标签打印记录-双联" if dual else "标签打印记录"
    return xlsx_response(workbook, export_filename(prefix))


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def label_export_history(request):
    """按当前筛选条件导出打印记录（xlsx）。"""
    return _export_history(request)
