"""API：BOM 导入与缺口分析。"""

import json
from pathlib import Path

from django.core.paginator import Paginator
from django.db.models import Count
from django.views.decorators.csrf import csrf_exempt

from boms.importers import (
    BOM_TEMPLATE_FILENAME,
    BomImportError,
    build_bom_template,
    import_bom,
    xlsx_response,
)
from boms.models import Bom
from boms.services import analyze_bom
from accounts.roles import is_warehouse_admin
from boms.xml_importers import (
    MAPPING_FIELDS,
    import_xml_bom,
    inspect_xml,
    read_xml,
)

from .auth import api_auth_required
from .serializers import bom_detail_payload, bom_summary_payload
from .utils import (
    api_methods,
    error_response,
    forbidden_response,
    json_response,
    paginated,
    requested_page_size,
)


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def bom_list(request):
    qs = (
        Bom.objects.select_related("created_by")
        .annotate(item_count=Count("items"))
        .order_by("-created_at")
    )
    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(name__icontains=keyword)

    paginator = Paginator(qs, requested_page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return json_response(paginated(
        paginator, page_obj,
        [bom_summary_payload(bom, bom.item_count) for bom in page_obj],
    ))


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def bom_import(request):
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以导入 BOM。")
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return error_response("请上传 file 字段（.xlsx/.csv/.xml）。", 400, "missing_file")
    if (getattr(uploaded, "name", "") or "").lower().endswith(".xml"):
        return error_response(
            "XML 请使用 /api/v1/boms/import/xml/ 并提供字段映射；"
            "可先调用 /api/v1/boms/import/xml/preview/ 获取建议映射。",
            400,
            "xml_mapping_required",
        )

    name = (request.POST.get("name") or "").strip()
    if not name:
        name = Path(getattr(uploaded, "name", "") or "").stem or "未命名 BOM"
    description = (request.POST.get("description") or "").strip()

    try:
        bom, result = import_bom(uploaded, request.user, name, description)
    except BomImportError as exc:
        return error_response(str(exc), 400, "invalid_file")

    analysis = analyze_bom(bom)
    return json_response({
        "result": result,
        "bom": bom_detail_payload(bom, analysis),
    }, status=201)


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def bom_import_xml_preview(request):
    """上传 XML，返回行节点/字段路径与建议映射。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以导入 BOM。")
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return error_response("请上传 file 字段（.xml）。", 400, "missing_file")

    try:
        _text, root = read_xml(uploaded)
    except BomImportError as exc:
        return error_response(str(exc), 400, "invalid_file")

    info = inspect_xml(root)
    return json_response({
        "source_name": getattr(uploaded, "name", ""),
        "row_candidates": info["row_candidates"],
        "field_paths": info["field_paths"],
        "suggested_row_tag": info["suggested_row_tag"],
        "suggested_mapping": info["suggested_mapping"],
        "mapping_fields": info["mapping_fields"],
    })


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def bom_import_xml(request):
    """按用户提供的 XML 映射导入 BOM。"""
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以导入 BOM。")
    uploaded = request.FILES.get("file")
    if uploaded is None:
        return error_response("请上传 file 字段（.xml）。", 400, "missing_file")

    row_tag = (request.POST.get("row_tag") or "").strip()
    if not row_tag:
        return error_response("请提供 row_tag（行节点名）。", 400, "missing_row_tag")

    mapping_raw = request.POST.get("mapping") or ""
    if mapping_raw:
        try:
            mapping = json.loads(mapping_raw)
        except (TypeError, ValueError):
            return error_response("mapping 必须是合法 JSON 对象。", 400, "invalid_mapping")
        if not isinstance(mapping, dict):
            return error_response("mapping 必须是 JSON 对象。", 400, "invalid_mapping")
    else:
        mapping = {
            key: (request.POST.get(f"map_{key}") or "").strip()
            for key, _label in MAPPING_FIELDS
        }

    name = (request.POST.get("name") or "").strip()
    if not name:
        name = Path(getattr(uploaded, "name", "") or "").stem or "未命名 BOM"
    description = (request.POST.get("description") or "").strip()

    try:
        text, _root = read_xml(uploaded)
        bom, result = import_xml_bom(
            text, row_tag, mapping, request.user, name, description,
            getattr(uploaded, "name", ""),
        )
    except BomImportError as exc:
        return error_response(str(exc), 400, "invalid_file")

    analysis = analyze_bom(bom)
    return json_response({
        "result": result,
        "bom": bom_detail_payload(bom, analysis),
    }, status=201)


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def bom_import_template(request):
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以下载 BOM 导入模板。")
    return xlsx_response(build_bom_template(), BOM_TEMPLATE_FILENAME)


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def bom_detail(request, pk):
    bom = Bom.objects.select_related("created_by").filter(pk=pk).first()
    if bom is None:
        return error_response("BOM 不存在。", 404, "not_found")
    return json_response(bom_detail_payload(bom, analyze_bom(bom)))


@csrf_exempt
@api_methods(["POST", "DELETE"])
@api_auth_required
def bom_delete(request, pk):
    if not is_warehouse_admin(request.user):
        return forbidden_response("只有仓库管理员可以删除 BOM。")
    bom = Bom.objects.filter(pk=pk).first()
    if bom is None:
        return error_response("BOM 不存在。", 404, "not_found")

    name = bom.name
    bom.delete()
    return json_response({"detail": f"BOM「{name}」已删除。", "id": pk})
