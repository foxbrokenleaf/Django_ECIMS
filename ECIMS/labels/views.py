"""labels 应用视图：元件标签导出与扫码查询。

标签打印功能已移除，只保留：
- 标签导出主页：筛选、勾选元件并导出 Excel；
- 导出列表：保存在 session 中的元件清单；
- 元件标签清单 Excel 导出（单联 / 双联）；
- 扫码查询：按元件 UID 查看信息。
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import F
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from accounts.roles import can_export_labels
from components.models import Category, Component

from .exports import build_component_workbook, export_filename, xlsx_response
from .queries import filter_components as _filter_components
from .selection import (
    add_to_list,
    clear_list,
    get_list_components,
    get_list_count,
    remove_from_list,
)

PAGE_SIZE = 20


@login_required
def home(request):
    """标签导出主页：筛选元件并导出 Excel。"""
    if not can_export_labels(request.user):
        raise PermissionDenied("只有仓库管理员和运维管理员可以导出标签。")
    qs, filters = _filter_components(request)
    page_obj = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))

    return render(request, "labels/home.html", {
        "components": page_obj,
        "page_obj": page_obj,
        "is_paginated": page_obj.has_other_pages(),
        "total_count": page_obj.paginator.count,
        "low_stock_count": qs.filter(stock_quantity__lte=F("safety_stock")).count(),
        "categories": Category.objects.filter(is_active=True),
        "mount_types": Component.MountType.choices,
        "filters": filters,
        "label_list_count": get_list_count(request),
    })


def _safe_next(request, default="labels:home"):
    target = request.POST.get("next") or ""
    if target and url_has_allowed_host_and_scheme(
        target,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return target
    return reverse(default)


def _label_list_context(request):
    components = get_list_components(request)
    return {
        "components": components,
        "total_count": len(components),
        "label_list_count": len(components),
    }


@login_required
def label_list(request):
    """导出列表：session 中保存的元件清单。"""
    if not can_export_labels(request.user):
        raise PermissionDenied("只有仓库管理员和运维管理员可以导出标签。")
    return render(request, "labels/list.html", _label_list_context(request))


@login_required
@require_POST
def label_list_add(request):
    if not can_export_labels(request.user):
        raise PermissionDenied("只有仓库管理员和运维管理员可以使用导出列表。")
    single = request.POST.get("add_component")
    if single:
        values = [single]
    else:
        values = request.POST.getlist("component")

    added, skipped = add_to_list(request, values)
    if added:
        messages.success(request, f"已加入 {added} 个元件到导出列表。")
    if skipped:
        messages.warning(
            request,
            f"{skipped} 个元件已在列表中、已停用或列表已满（最多 500 个），已跳过。",
        )
    if not added and not skipped:
        messages.warning(request, "请先勾选需要加入列表的元件。")
    return redirect(_safe_next(request))


@login_required
@require_POST
def label_list_remove(request):
    if not can_export_labels(request.user):
        raise PermissionDenied("只有仓库管理员和运维管理员可以使用导出列表。")
    if remove_from_list(request, request.POST.get("remove_component")):
        messages.success(request, "已从列表中移除。")
    return redirect("labels:list")


@login_required
@require_POST
def label_list_clear(request):
    if not can_export_labels(request.user):
        raise PermissionDenied("只有仓库管理员和运维管理员可以使用导出列表。")
    clear_list(request)
    messages.success(request, "导出列表已清空。")
    return redirect("labels:list")


def _is_dual_export(request):
    """导出版式参数：``layout=dual`` 时输出双联表，默认输出单联表。"""
    value = request.POST.get("layout") or request.GET.get("layout") or ""
    return value.strip() == "dual"


def _selected_component_ids(request):
    """读取勾选的元件 ID；支持 POST 的 component[] 与 GET 的 ids=1,2。"""
    ids = []
    for value in request.POST.getlist("component"):
        if str(value).isdigit():
            ids.append(int(value))
    for raw in request.GET.getlist("ids"):
        for value in str(raw).split(","):
            if value.strip().isdigit():
                ids.append(int(value.strip()))
    return list(dict.fromkeys(ids))


@login_required
def export_components(request):
    """按当前筛选条件或勾选的元件导出元件标签清单为 Excel。

    - 不传勾选：按当前筛选条件导出全部（不受分页限制）；
    - 传 ``component`` 多选或 ``ids=1,2``：只导出所选元件；
    - 通过 ``?layout=dual`` 可导出双联表。
    """
    if not can_export_labels(request.user):
        raise PermissionDenied("只有仓库管理员和运维管理员可以导出标签。")
    selected_ids = _selected_component_ids(request)
    selected_mode = bool(selected_ids) or request.POST.get("export_selected") == "1"

    if selected_mode and not selected_ids:
        messages.warning(request, "请先勾选需要导出的元件。")
        return redirect("labels:home")

    if selected_ids:
        order = {pk: index for index, pk in enumerate(selected_ids)}
        components = sorted(
            Component.objects.filter(
                pk__in=selected_ids, is_active=True,
            ).select_related("category"),
            key=lambda component: order.get(component.pk, 0),
        )
    else:
        components, _ = _filter_components(request)

    dual = _is_dual_export(request)
    workbook = build_component_workbook(components, dual=dual)
    prefix = "元件标签清单-双联" if dual else "元件标签清单"
    return xlsx_response(workbook, export_filename(prefix))


@login_required
def scan_component(request, uid):
    """扫码查询：按元件 UID 展示元件信息。"""
    component = get_object_or_404(
        Component.objects.select_related("category", "category__parent"), uid=uid,
    )
    return render(request, "labels/scan.html", {"component": component})
