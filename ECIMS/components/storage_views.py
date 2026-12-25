"""存放管理：容器 CRUD、容器搜索与元件分配工作台。"""

from urllib.parse import urlencode

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.roles import is_warehouse_admin

from .forms import StorageContainerForm
from .models import (
    Category,
    Component,
    StorageContainer,
    category_subtree_ids,
    component_keyword_q,
)
from .storage_exports import (
    all_storage_export_response,
    storage_export_response,
)

PAGE_SIZE = 20


def _component_filters(qs, params, prefix):
    q = (params.get(f"{prefix}_q") or "").strip()
    if q:
        qs = qs.filter(component_keyword_q(q))

    package = (params.get(f"{prefix}_package") or "").strip()
    if package:
        qs = qs.filter(package__icontains=package)

    category = (params.get(f"{prefix}_category") or "").strip()
    if category.isdigit():
        qs = qs.filter(category_id__in=category_subtree_ids(int(category)))
    return qs


def _filter_context(params, prefix):
    return {
        "q": (params.get(f"{prefix}_q") or "").strip(),
        "package": (params.get(f"{prefix}_package") or "").strip(),
        "category": (params.get(f"{prefix}_category") or "").strip(),
    }


def _workspace_redirect(container, params):
    query = {"container": container.pk}
    for prefix in ("left", "right"):
        for key in ("q", "package", "category"):
            value = (params.get(f"{prefix}_{key}") or "").strip()
            if value:
                query[f"{prefix}_{key}"] = value
    return redirect(
        f"{reverse('components:storage_workspace')}?{urlencode(query)}"
    )


@login_required
def storage_container_list(request):
    qs = StorageContainer.objects.annotate(
        component_count=Count(
            "components", filter=Q(components__is_active=True),
        ),
    ).order_by("name")
    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(
            Q(name__icontains=keyword)
            | Q(storage_grid__icontains=keyword)
            | Q(uid__icontains=keyword)
        )
    page_obj = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "storage/container_list.html", {
        "containers": page_obj,
        "page_obj": page_obj,
        "is_paginated": page_obj.has_other_pages(),
        "total_count": page_obj.paginator.count,
        "keyword": keyword,
    })


@login_required
def storage_container_search(request):
    query = (request.GET.get("q") or "").strip()
    qs = StorageContainer.objects.all()
    if query:
        qs = qs.filter(
            Q(name__icontains=query)
            | Q(storage_grid__icontains=query)
            | Q(uid__icontains=query)
        )
    results = []
    for container in qs.order_by("name")[:30]:
        results.append({
            "id": container.pk,
            "name": container.name,
            "storage_grid": container.storage_grid,
            "uid": str(container.uid),
            "label": str(container),
        })
    return JsonResponse({"query": query, "results": results})


@login_required
def storage_container_create(request):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以新建存放容器。")
    if request.method == "POST":
        form = StorageContainerForm(request.POST)
        if form.is_valid():
            container = form.save(commit=False)
            container.created_by = request.user
            container.save()
            messages.success(request, f"存放容器「{container.name}」创建成功。")
            return redirect(
                f"{reverse('components:storage_workspace')}?container={container.pk}"
            )
    else:
        form = StorageContainerForm()
    return render(request, "storage/container_form.html", {
        "form": form,
        "action": "create",
    })


@login_required
def storage_container_edit(request, pk):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以编辑存放容器。")
    container = get_object_or_404(StorageContainer, pk=pk)
    old_location = container.storage_grid or container.name

    if request.method == "POST":
        form = StorageContainerForm(request.POST, instance=container)
        if form.is_valid():
            container = form.save()
            new_location = container.storage_grid or container.name
            if new_location != old_location:
                Component.objects.filter(
                    storage_container=container, storage_location=old_location,
                ).update(storage_location=new_location)
            messages.success(request, "存放容器已更新。")
            return redirect("components:storage_container_list")
    else:
        form = StorageContainerForm(instance=container)
    return render(request, "storage/container_form.html", {
        "form": form,
        "container": container,
        "action": "edit",
    })


@login_required
def storage_container_delete(request, pk):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以删除存放容器。")
    container = get_object_or_404(StorageContainer, pk=pk)
    if request.method == "POST":
        name = container.name
        locations = [value for value in (
            container.storage_grid, container.name,
        ) if value]
        component_ids = list(
            container.components.values_list("pk", flat=True),
        )
        if component_ids:
            Component.objects.filter(pk__in=component_ids).update(
                storage_container=None,
            )
            if locations:
                Component.objects.filter(
                    pk__in=component_ids, storage_location__in=locations,
                ).update(storage_location="")
        container.delete()
        messages.success(request, f"存放容器「{name}」已删除，元件已移出。")
        return redirect("components:storage_container_list")
    return render(request, "storage/container_confirm_delete.html", {
        "container": container,
        "component_count": container.components.count(),
    })


@login_required
def storage_workspace(request):
    container_id = (request.GET.get("container") or "").strip()
    container = None
    if container_id.isdigit():
        container = StorageContainer.objects.filter(pk=int(container_id)).first()

    context = {
        "container": container,
        "containers": StorageContainer.objects.all(),
        "categories": Category.objects.filter(is_active=True),
        "left_filters": _filter_context(request.GET, "left"),
        "right_filters": _filter_context(request.GET, "right"),
        "left_page": None,
        "right_page": None,
        "left_total": 0,
        "right_total": 0,
    }
    if container is None:
        return render(request, "storage/workspace.html", context)

    left_qs = _component_filters(
        Component.objects.filter(is_active=True)
        .exclude(storage_container=container)
        .select_related("category", "storage_container"),
        request.GET,
        "left",
    )
    right_qs = _component_filters(
        Component.objects.filter(
            is_active=True, storage_container=container,
        ).select_related("category", "storage_container"),
        request.GET,
        "right",
    )

    context.update({
        "left_page": Paginator(left_qs, PAGE_SIZE).get_page(
            request.GET.get("lpage"),
        ),
        "right_page": Paginator(right_qs, PAGE_SIZE).get_page(
            request.GET.get("rpage"),
        ),
        "left_total": left_qs.count(),
        "right_total": right_qs.count(),
    })
    return render(request, "storage/workspace.html", context)


@login_required
def storage_export_all(request):
    """导出全部容器汇总和全部已存放元件。"""
    containers = StorageContainer.objects.annotate(
        component_count=Count(
            "components", filter=Q(components__is_active=True),
        ),
    ).order_by("name")
    components = (
        Component.objects.filter(
            is_active=True, storage_container__isnull=False,
        )
        .select_related("category", "storage_container")
        .order_by("storage_container__name", "category__name", "name")
    )
    return all_storage_export_response(containers, components)


@login_required
def storage_export(request, pk):
    """导出当前容器中（可按右侧筛选）的存放元件。"""
    container = get_object_or_404(StorageContainer, pk=pk)
    components = _component_filters(
        Component.objects.filter(
            is_active=True, storage_container=container,
        ).select_related("category"),
        request.GET,
        "right",
    )
    return storage_export_response(container, components)


@login_required
@require_POST
def storage_assign(request):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以调整元件存放位置。")
    container_id = (request.POST.get("container") or "").strip()
    container = None
    if container_id.isdigit():
        container = StorageContainer.objects.filter(pk=int(container_id)).first()
    if container is None:
        messages.error(request, "请先选择存放容器。")
        return redirect("components:storage_workspace")

    action = (request.POST.get("action") or "").strip()
    left_qs = _component_filters(
        Component.objects.filter(is_active=True).exclude(
            storage_container=container,
        ),
        request.POST,
        "left",
    )
    right_qs = _component_filters(
        Component.objects.filter(
            is_active=True, storage_container=container,
        ),
        request.POST,
        "right",
    )
    location = container.storage_grid or container.name
    locations = [value for value in (
        container.storage_grid, container.name,
    ) if value]
    count = 0

    if action == "move_selected":
        ids = [
            int(value) for value in request.POST.getlist("left_ids")
            if str(value).isdigit()
        ]
        if ids:
            count = Component.objects.filter(
                pk__in=ids, is_active=True,
            ).update(
                storage_container=container, storage_location=location,
            )
    elif action == "move_single":
        component_id = (request.POST.get("component_id") or "").strip()
        if component_id.isdigit():
            count = Component.objects.filter(
                pk=int(component_id), is_active=True,
            ).update(
                storage_container=container, storage_location=location,
            )
    elif action == "move_all":
        count = left_qs.update(
            storage_container=container, storage_location=location,
        )
    elif action == "remove_selected":
        ids = [
            int(value) for value in request.POST.getlist("right_ids")
            if str(value).isdigit()
        ]
        if ids:
            count = Component.objects.filter(
                pk__in=ids, is_active=True, storage_container=container,
            ).update(storage_container=None)
            if locations:
                Component.objects.filter(
                    pk__in=ids, storage_location__in=locations,
                ).update(storage_location="")
    elif action == "remove_all":
        right_ids = list(right_qs.values_list("pk", flat=True))
        count = right_qs.update(storage_container=None)
        if locations and right_ids:
            Component.objects.filter(
                pk__in=right_ids, storage_location__in=locations,
            ).update(storage_location="")

    if action in ("move_selected", "move_single", "move_all"):
        messages.success(request, f"已放入容器：{count} 个元件。")
    elif action in ("remove_selected", "remove_all"):
        messages.success(request, f"已从容器移出：{count} 个元件。")
    else:
        messages.warning(request, "未知的移动操作。")
    return _workspace_redirect(container, request.POST)
