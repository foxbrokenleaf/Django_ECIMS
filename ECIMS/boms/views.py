"""BOM 视图：列表、导入、缺口分析。"""

from pathlib import Path

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.roles import is_warehouse_admin

from .importers import (
    MAX_BOM_ROWS,
    BomImportError,
    build_bom_template,
    import_bom,
    xlsx_response,
)
from .models import Bom
from .services import analyze_bom
from .xml_importers import (
    MAPPING_FIELDS,
    import_xml_bom,
    inspect_xml,
    read_xml,
    read_xml_from_text,
)

PAGE_SIZE = 20
XML_SESSION_KEY = "bom_xml_pending"


@login_required
def bom_list(request):
    qs = (
        Bom.objects.select_related("created_by")
        .annotate(item_count=Count("items"))
        .order_by("-created_at")
    )
    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(name__icontains=keyword)
    page_obj = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "boms/bom_list.html", {
        "boms": page_obj,
        "page_obj": page_obj,
        "is_paginated": page_obj.has_other_pages(),
        "total_count": page_obj.paginator.count,
        "keyword": keyword,
    })


@login_required
def bom_import(request):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以导入 BOM。")
    result = None
    bom = None

    if request.method == "POST":
        uploaded = request.FILES.get("file")
        name = (request.POST.get("name") or "").strip()
        description = (request.POST.get("description") or "").strip()

        if uploaded is None:
            messages.error(request, "请选择要导入的 BOM 文件（.xlsx/.csv/.xml）。")
        else:
            if not name:
                name = Path(getattr(uploaded, "name", "") or "").stem or "未命名 BOM"

            if (getattr(uploaded, "name", "") or "").lower().endswith(".xml"):
                try:
                    xml_text, root = read_xml(uploaded)
                except BomImportError as exc:
                    messages.error(request, str(exc))
                else:
                    info = inspect_xml(root)
                    request.session[XML_SESSION_KEY] = {
                        "xml": xml_text,
                        "name": name,
                        "description": description,
                        "source_name": getattr(uploaded, "name", ""),
                    }
                    messages.info(request, "已读取 XML，请确认字段映射后导入。")
                    return render(request, "boms/bom_xml_mapping.html", {
                        "info": info,
                        "name": name,
                        "description": description,
                        "source_name": getattr(uploaded, "name", ""),
                        "row_tag": info["suggested_row_tag"],
                        "mapping": info["suggested_mapping"],
                    })
            else:
                try:
                    bom, result = import_bom(uploaded, request.user, name, description)
                except BomImportError as exc:
                    messages.error(request, str(exc))
                else:
                    messages.success(
                        request,
                        f"BOM「{bom.name}」导入完成：匹配 {result['matched']} 行，"
                        f"未匹配 {result['unmatched']} 行。",
                    )
                    if result["errors"]:
                        messages.warning(
                            request,
                            f"{len(result['errors'])} 行需要人工确认，请查看下方明细。",
                        )

    return render(request, "boms/bom_import.html", {
        "result": result,
        "bom": bom,
        "max_rows": MAX_BOM_ROWS,
    })


@login_required
@require_POST
def bom_import_xml(request):
    """按用户配置的 XML 映射完成导入。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以导入 BOM。")
    pending = request.session.get(XML_SESSION_KEY)
    if not pending:
        messages.error(request, "XML 导入会话已过期，请重新上传。")
        return redirect("boms:bom_import")

    row_tag = (request.POST.get("row_tag") or "").strip()
    mapping = {
        key: (request.POST.get(f"map_{key}") or "").strip()
        for key, _label in MAPPING_FIELDS
    }

    try:
        bom, result = import_xml_bom(
            pending["xml"],
            row_tag,
            mapping,
            request.user,
            pending.get("name", ""),
            pending.get("description", ""),
            pending.get("source_name", ""),
        )
    except BomImportError as exc:
        messages.error(request, str(exc))
        try:
            _xml_text, root = read_xml_from_text(pending["xml"])
            info = inspect_xml(root)
        except BomImportError:
            request.session.pop(XML_SESSION_KEY, None)
            return redirect("boms:bom_import")
        return render(request, "boms/bom_xml_mapping.html", {
            "info": info,
            "name": pending.get("name", ""),
            "description": pending.get("description", ""),
            "source_name": pending.get("source_name", ""),
            "row_tag": row_tag or info["suggested_row_tag"],
            "mapping": mapping,
        })

    request.session.pop(XML_SESSION_KEY, None)
    messages.success(
        request,
        f"BOM「{bom.name}」导入完成：匹配 {result['matched']} 行，"
        f"未匹配 {result['unmatched']} 行。",
    )
    if result["errors"]:
        messages.warning(
            request,
            f"{len(result['errors'])} 行需要人工确认，请查看下方明细。",
        )
    return render(request, "boms/bom_import.html", {
        "result": result,
        "bom": bom,
        "max_rows": MAX_BOM_ROWS,
    })


@login_required
def bom_import_template(request):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以下载 BOM 导入模板。")
    return xlsx_response(build_bom_template())


@login_required
def bom_detail(request, pk):
    bom = get_object_or_404(
        Bom.objects.select_related("created_by"), pk=pk,
    )
    analysis = analyze_bom(bom)
    return render(request, "boms/bom_detail.html", {
        "bom": bom,
        "analysis": analysis,
    })


@login_required
@require_POST
def bom_delete(request, pk):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以删除 BOM。")
    bom = get_object_or_404(Bom, pk=pk)
    name = bom.name
    bom.delete()
    messages.success(request, f"BOM「{name}」已删除。")
    return redirect("boms:bom_list")
