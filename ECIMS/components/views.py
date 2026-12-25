# Create your views here.
import json
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count, F, Q, Sum
from django.db.models.deletion import ProtectedError
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.dateparse import parse_date
from django.views.decorators.http import require_POST

from accounts.roles import is_warehouse_admin

from .forms import ComponentForm, StockAdjustForm
from .importers import (
    MAX_IMPORT_ROWS,
    ImportFileError,
    build_import_template,
    import_components,
    xlsx_response,
)
from .price_importers import (
    build_price_template,
    import_reference_prices,
    price_xlsx_response,
)
from .models import (
    Category,
    Component,
    StockRecord,
    category_subtree_ids,
    component_keyword_q,
)
from .services import (
    MAX_BULK_CATEGORIES,
    InsufficientStock,
    bulk_create_categories,
    create_component_from_form,
    find_category_by_path,
    register_stock_movement,
)

PAGE_SIZE = 20


@login_required
def component_dashboard(request):
    """库存图表：总量、元件数、低库存、品类/安装方式分布等。"""
    active = Component.objects.filter(is_active=True)
    total_components = active.count()
    total_stock = active.aggregate(
        total=Sum("stock_quantity"),
    )["total"] or 0
    low_stock_count = active.filter(
        stock_quantity__lte=F("safety_stock"),
    ).count()
    normal_stock_count = max(total_components - low_stock_count, 0)
    stock_value = sum(
        (
            component.stock_quantity * component.reference_price
            for component in active.only("stock_quantity", "reference_price")
        ),
        Decimal("0.00"),
    )

    mount_labels = dict(Component.MountType.choices)
    mount_stats = []
    for row in (
        active.values("mount_type")
        .annotate(count=Count("pk"), stock=Sum("stock_quantity"))
        .order_by("-count")
    ):
        mount_stats.append({
            "label": mount_labels.get(row["mount_type"], row["mount_type"]),
            "count": row["count"],
            "stock": row["stock"] or 0,
        })

    category_stats = list(
        Category.objects.filter(is_active=True)
        .annotate(
            component_count=Count(
                "components",
                filter=Q(components__is_active=True),
            ),
        )
        .filter(component_count__gt=0)
        .order_by("-component_count", "name")[:10]
    )
    top_stock = list(active.order_by("-stock_quantity")[:10])

    chart_data = {
        "category": {
            "labels": [category.full_path for category in category_stats],
            "values": [category.component_count for category in category_stats],
        },
        "mount": {
            "labels": [row["label"] for row in mount_stats],
            "values": [row["count"] for row in mount_stats],
        },
        "status": {
            "labels": ["低库存", "正常"],
            "values": [low_stock_count, normal_stock_count],
        },
        "top_stock": {
            "labels": [
                f"{component.name}（{component.model_number}）"
                for component in top_stock
            ],
            "values": [component.stock_quantity for component in top_stock],
        },
    }
    chart_data_json = (
        json.dumps(chart_data, ensure_ascii=False)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )

    return render(request, "components/dashboard.html", {
        "total_components": total_components,
        "total_stock": total_stock,
        "low_stock_count": low_stock_count,
        "normal_stock_count": normal_stock_count,
        "category_count": Category.objects.filter(is_active=True).count(),
        "stock_value": stock_value,
        "stock_record_count": StockRecord.objects.count(),
        "mount_stats": mount_stats,
        "category_stats": category_stats,
        "top_stock": top_stock,
        "chart_data_json": chart_data_json,
    })


def _category_tree_roots(keyword=""):
    """构建品类树；可按名称过滤，只保留匹配节点及其祖先。"""
    categories = list(
        Category.objects.filter(is_active=True)
        .select_related("parent")
        .annotate(
            component_count=Count(
                "components",
                filter=Q(components__is_active=True),
            ),
        )
        .order_by("name")
    )
    by_id = {category.pk: category for category in categories}

    keyword = (keyword or "").strip().lower()
    if keyword:
        visible_ids = set()
        for category in categories:
            if keyword not in category.name.lower():
                continue
            node = category
            while node is not None and node.pk not in visible_ids:
                visible_ids.add(node.pk)
                node = by_id.get(node.parent_id)
        categories = [
            category for category in categories
            if category.pk in visible_ids
        ]

    children_map = {}
    for category in categories:
        children_map.setdefault(category.parent_id, []).append(category)

    def build_node(category, ancestors):
        if category.pk in ancestors:
            return None
        node = {
            "category": category,
            "component_count": category.component_count,
            "children": [],
        }
        for child in children_map.get(category.pk, []):
            child_node = build_node(child, ancestors | {category.pk})
            if child_node is not None:
                node["children"].append(child_node)
        return node

    roots = [
        build_node(category, frozenset())
        for category in children_map.get(None, [])
    ]
    roots = [node for node in roots if node is not None]

    shown_ids = set()

    def mark(nodes):
        for node in nodes:
            shown_ids.add(node["category"].pk)
            mark(node["children"])

    mark(roots)
    for category in categories:
        if category.pk not in shown_ids:
            node = build_node(category, frozenset())
            if node is not None:
                roots.append(node)
                mark([node])
    return roots, categories


@login_required
def category_list(request):
    keyword = (request.GET.get("q") or "").strip()
    roots, categories = _category_tree_roots(keyword)
    page_obj = Paginator(roots, PAGE_SIZE).get_page(request.GET.get("page"))
    return render(request, "components/category_list.html", {
        "roots": page_obj,
        "page_obj": page_obj,
        "is_paginated": page_obj.has_other_pages(),
        "total_count": len(categories),
        "keyword": keyword,
    })


@login_required
def category_search(request):
    """品类自动补全：按关键词搜索完整路径，返回 JSON。"""
    query = (request.GET.get("q") or "").strip()
    exclude = (request.GET.get("exclude") or "").strip()
    excluded_ids = set()
    if exclude.isdigit():
        excluded_ids = set(category_subtree_ids(int(exclude)))
    categories = (
        Category.objects.filter(is_active=True)
        .select_related(
            "parent", "parent__parent", "parent__parent__parent",
            "parent__parent__parent__parent",
        )
        .order_by("name")
    )
    results = []
    lower_query = query.lower()
    for category in categories:
        if category.pk in excluded_ids:
            continue
        path = category.full_path
        if not lower_query or lower_query in path.lower():
            results.append({
                "id": category.pk,
                "name": category.name,
                "full_path": path,
            })
            if len(results) >= 30:
                break
    return JsonResponse({"query": query, "results": results})


@login_required
def category_tree(request):
    """品类树：以自上而下的树形图展示完整层级。"""
    keyword = (request.GET.get("q") or "").strip()
    roots, categories = _category_tree_roots(keyword)
    return render(request, "components/category_tree.html", {
        "roots": roots,
        "total_count": len(categories),
        "keyword": keyword,
    })


@login_required
def category_detail(request, pk):
    category = get_object_or_404(Category, pk=pk)
    return render(request, "components/category_detail.html", {
        "category": category,
        "children": category.children.filter(is_active=True),
        "components": category.components.filter(is_active=True)[:20],
    })


def _resolve_category_parent(parent_id, parent_path, exclude_ids=None):
    """解析上级品类：优先 ID，其次完整路径；空表示顶级。"""
    parent = None
    if parent_id:
        if not str(parent_id).isdigit():
            raise ValueError("上级品类参数不正确。")
        parent = Category.objects.filter(
            pk=int(parent_id), is_active=True,
        ).first()
        if parent is None:
            raise ValueError("上级品类不存在。")
    elif parent_path:
        parent = find_category_by_path(parent_path)
        if parent is None:
            raise ValueError("上级品类不存在，请从下拉列表中选择。")

    if parent is not None and exclude_ids and parent.pk in exclude_ids:
        raise ValueError("上级品类不能是自身或自己的子品类。")
    return parent


def _category_form_context(
    action, category=None, parent=None, name="", description="",
):
    return {
        "action": action,
        "category": category,
        "name_value": name,
        "description_value": description,
        "selected_parent": str(parent.pk) if parent else "",
        "selected_parent_path": parent.full_path if parent else "",
        "exclude_id": str(category.pk) if category else "",
    }


@login_required
def category_create(request):
    """新增品类：仅仓库管理员可操作。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以新增品类。")

    parent_id = request.POST.get("parent") or request.GET.get("parent") or ""
    parent_path = request.POST.get("parent_path") or ""
    parent = None
    name = ""
    description = ""

    if request.method == "POST":
        name = request.POST.get("name", "")
        description = request.POST.get("description", "")
        try:
            parent = _resolve_category_parent(parent_id, parent_path)
        except ValueError as exc:
            messages.error(request, str(exc))
        else:
            if not name:
                messages.error(request, "品类名称不能为空")
            else:
                Category.objects.create(
                    name=name,
                    parent=parent,
                    description=description,
                )
                messages.success(request, f"品类「{name}」创建成功")
                return redirect("components:category_list")
    elif parent_id and str(parent_id).isdigit():
        parent = Category.objects.filter(
            pk=int(parent_id), is_active=True,
        ).first()
        parent_path = parent.full_path if parent else ""

    return render(request, "components/category_form.html", _category_form_context(
        "create",
        parent=parent,
        name=name,
        description=description,
    ) | {"selected_parent_path": parent_path or (
        parent.full_path if parent else ""
    )})


@login_required
def category_bulk_create(request):
    """在指定品类下批量创建子品类（仅仓库管理员）。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以批量新增品类。")

    parent_id = request.POST.get("parent") or request.GET.get("parent") or ""
    names_text = request.POST.get("names", "")
    result = None

    if request.method == "POST":
        parent = None
        if parent_id:
            if not str(parent_id).isdigit():
                messages.error(request, "上级品类参数不正确。")
                parent_id = ""
            else:
                parent = get_object_or_404(Category, pk=parent_id)

        names = [line.strip() for line in names_text.splitlines() if line.strip()]
        if not names:
            messages.error(request, "请填写至少一个子品类名称。")
        else:
            try:
                result = bulk_create_categories(parent, names)
            except ValueError as exc:
                messages.error(request, str(exc))
            else:
                if result["created"]:
                    messages.success(
                        request, f"成功创建 {len(result['created'])} 个子品类。",
                    )
                if result["skipped"]:
                    messages.warning(
                        request,
                        f"{len(result['skipped'])} 个同名品类已存在，已跳过。",
                    )
                if result["errors"]:
                    messages.error(
                        request,
                        f"{len(result['errors'])} 个品类创建失败，请查看下方明细。",
                    )

    return render(request, "components/category_bulk_create.html", {
        "parents": Category.objects.filter(is_active=True),
        "parent_id": str(parent_id),
        "names": names_text,
        "result": result,
        "max_bulk": MAX_BULK_CATEGORIES,
    })


@login_required
def category_edit(request, pk):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以编辑品类。")
    category = get_object_or_404(Category, pk=pk)
    name = category.name
    description = category.description
    parent = category.parent

    if request.method == "POST":
        name = request.POST.get("name", category.name)
        description = request.POST.get("description", category.description)
        parent_id = request.POST.get("parent") or ""
        parent_path = request.POST.get("parent_path") or ""

        if not name:
            messages.error(request, "品类名称不能为空。")
        else:
            try:
                parent = _resolve_category_parent(
                    parent_id,
                    parent_path,
                    exclude_ids=set(category_subtree_ids(category.pk)),
                )
            except ValueError as exc:
                messages.error(request, str(exc))
                parent = None
            else:
                category.name = name
                category.description = description
                category.parent = parent
                category.save()
                messages.success(request, "更新成功")
                return redirect("components:category_list")

    return render(request, "components/category_form.html", _category_form_context(
        "edit",
        category=category,
        parent=parent,
        name=name,
        description=description,
    ) | {
        "selected_parent_path": (
            parent.full_path if parent else request.POST.get("parent_path", "")
        ),
    })


@login_required
def category_delete(request, pk):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以删除品类。")
    category = get_object_or_404(Category, pk=pk)
    if request.method == "POST":
        name = category.name
        if category.children.exists():
            messages.error(request, "该品类下还有子品类，请先删除子品类。")
            return redirect("components:category_detail", pk=pk)
        if category.components.exists():
            messages.error(request, "该品类下还有元件，请先移动或删除元件。")
            return redirect("components:category_detail", pk=pk)
        try:
            category.delete()
        except ProtectedError:
            messages.error(request, "该品类仍被引用，无法删除。")
            return redirect("components:category_detail", pk=pk)
        messages.success(request, f"品类「{name}」已删除。")
        return redirect("components:category_list")
    return render(request, "components/category_confirm_delete.html", {"category": category})


# ---------------------------------------------------------------- 元件管理


@login_required
def component_list(request):
    qs = Component.objects.select_related(
        "category", "category__parent", "category__parent__parent",
    ).filter(is_active=True)

    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(component_keyword_q(keyword))

    category_id = (request.GET.get("category") or "").strip()
    category_path = (request.GET.get("category_path") or "").strip()
    selected_category = None
    if category_id.isdigit():
        selected_category = Category.objects.filter(
            pk=int(category_id), is_active=True,
        ).first()
    if selected_category is None and category_path:
        selected_category = find_category_by_path(category_path)

    if selected_category is not None:
        category_id = str(selected_category.pk)
        category_path = selected_category.full_path
        qs = qs.filter(category_id__in=category_subtree_ids(selected_category.pk))
    else:
        category_id = ""
        category_path = ""

    mount_type = (request.GET.get("mount_type") or "").strip()
    if mount_type:
        qs = qs.filter(mount_type=mount_type)

    low_stock = request.GET.get("low_stock") == "1"
    if low_stock:
        qs = qs.filter(stock_quantity__lte=F("safety_stock"))

    page_obj = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))
    view_mode = "grid" if request.GET.get("view") == "grid" else "list"

    return render(request, "components/component_list.html", {
        "components": page_obj,
        "page_obj": page_obj,
        "is_paginated": page_obj.has_other_pages(),
        "total_count": page_obj.paginator.count,
        "low_stock_count": qs.filter(stock_quantity__lte=F("safety_stock")).count(),
        "categories": Category.objects.filter(is_active=True),
        "mount_types": Component.MountType.choices,
        "view_mode": view_mode,
        "filters": {
            "q": keyword,
            "category": category_id,
            "category_path": category_path,
            "mount_type": mount_type,
            "low_stock": low_stock,
        },
    })


@login_required
def stock_record_list(request):
    """库存流水：列出所有数量变动记录（含操作人），支持筛选与分页。"""
    qs = (
        StockRecord.objects.select_related(
            "component", "component__category", "operator",
        )
        .exclude(quantity=0)
        .order_by("-created_at", "-pk")
    )

    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(
            Q(component__name__icontains=keyword)
            | Q(component__model_number__icontains=keyword)
            | Q(operator__username__icontains=keyword)
            | Q(remark__icontains=keyword)
            | Q(batch_number__icontains=keyword)
            | Q(storage_location__icontains=keyword)
        )

    record_type = (request.GET.get("record_type") or "").strip()
    if record_type not in dict(StockRecord.RecordType.choices):
        record_type = ""
    if record_type:
        qs = qs.filter(record_type=record_type)

    operator = (request.GET.get("operator") or "").strip()
    if operator.isdigit():
        qs = qs.filter(operator_id=int(operator))
    else:
        operator = ""

    component_id = (request.GET.get("component") or "").strip()
    selected_component = None
    if component_id.isdigit():
        selected_component = Component.objects.filter(pk=int(component_id)).first()
    if selected_component is not None:
        qs = qs.filter(component_id=selected_component.pk)
        component_id = str(selected_component.pk)
    else:
        component_id = ""

    start_date_text = (request.GET.get("start_date") or "").strip()
    start_date = parse_date(start_date_text) if start_date_text else None
    if start_date is None:
        start_date_text = ""
    else:
        qs = qs.filter(created_at__date__gte=start_date)

    end_date_text = (request.GET.get("end_date") or "").strip()
    end_date = parse_date(end_date_text) if end_date_text else None
    if end_date is None:
        end_date_text = ""
    else:
        qs = qs.filter(created_at__date__lte=end_date)

    page_obj = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))
    operators = list(
        StockRecord.objects.filter(operator__isnull=False)
        .order_by("operator__username")
        .values_list("operator_id", "operator__username")
        .distinct()
    )

    return render(request, "components/stock_record_list.html", {
        "records": page_obj,
        "page_obj": page_obj,
        "is_paginated": page_obj.has_other_pages(),
        "total_count": page_obj.paginator.count,
        "record_types": StockRecord.RecordType.choices,
        "operators": operators,
        "selected_component": selected_component,
        "filters": {
            "q": keyword,
            "record_type": record_type,
            "operator": operator,
            "component": component_id,
            "start_date": start_date_text,
            "end_date": end_date_text,
        },
    })


@login_required
def component_import(request):
    """批量导入元件（xlsx/csv，仅仓库管理员）。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以批量导入元件。")

    result = None
    if request.method == "POST":
        uploaded = request.FILES.get("file")
        if uploaded is None:
            messages.error(request, "请选择要导入的 .xlsx 或 .csv 文件。")
        else:
            try:
                result = import_components(uploaded, request.user)
            except ImportFileError as exc:
                messages.error(request, str(exc))
            else:
                if result["created"]:
                    messages.success(
                        request, f"成功导入 {result['created']} 个元件。",
                    )
                if result["failed"]:
                    messages.warning(
                        request,
                        f"{result['failed']} 行导入失败，请查看下方错误明细。",
                    )

    return render(request, "components/component_import.html", {
        "result": result,
        "max_rows": MAX_IMPORT_ROWS,
    })


@login_required
def component_import_template(request):
    """下载批量导入模板（仅仓库管理员）。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以下载导入模板。")
    return xlsx_response(build_import_template())


@login_required
def component_price_import(request):
    """按元件 UID 导入参考单价（仅仓库管理员）。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以导入参考单价。")

    result = None
    if request.method == "POST":
        uploaded = request.FILES.get("file")
        if uploaded is None:
            messages.error(request, "请选择要导入的 .xlsx 或 .csv 文件。")
        else:
            try:
                result = import_reference_prices(uploaded)
            except ImportFileError as exc:
                messages.error(request, str(exc))
            else:
                if result["updated"]:
                    messages.success(
                        request, f"成功更新 {result['updated']} 个元件的参考单价。",
                    )
                if result["failed"]:
                    messages.warning(
                        request,
                        f"{result['failed']} 行更新失败，请查看下方错误明细。",
                    )

    return render(request, "components/component_price_import.html", {
        "result": result,
        "max_rows": MAX_IMPORT_ROWS,
    })


@login_required
def component_price_import_template(request):
    """下载按 UID 导入参考单价的模板（仅仓库管理员）。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以下载单价导入模板。")
    return price_xlsx_response(build_price_template())


@login_required
def component_detail(request, pk):
    component = get_object_or_404(
        Component.objects.select_related("category", "created_by"), pk=pk
    )
    return render(request, "components/component_detail.html", {
        "component": component,
        "records": component.stock_records.select_related("operator")[:20],
        "stock_form": StockAdjustForm(component=component),
    })


@login_required
def component_create(request):
    """新增元件：仅仓库管理员可操作。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以新增元件。")

    if request.method == "POST":
        form = ComponentForm(request.POST, request.FILES)
        if form.is_valid():
            component = create_component_from_form(form, request.user)
            messages.success(request, f"元件「{component.name}」创建成功")
            return redirect("components:component_detail", pk=component.pk)
    else:
        form = ComponentForm()

    return render(request, "components/component_form.html", {
        "form": form,
        "action": "create",
    })


@login_required
def component_edit(request, pk):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以编辑元件。")
    component = get_object_or_404(Component, pk=pk)
    if request.method == "POST":
        form = ComponentForm(request.POST, request.FILES, instance=component)
        if form.is_valid():
            form.save()
            messages.success(request, f"元件「{component.name}」已更新")
            return redirect("components:component_detail", pk=component.pk)
    else:
        form = ComponentForm(instance=component)

    return render(request, "components/component_form.html", {
        "form": form,
        "component": component,
        "action": "edit",
    })


@login_required
def component_delete(request, pk):
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以删除元件。")
    component = get_object_or_404(Component, pk=pk)
    if request.method == "POST":
        name = component.name
        try:
            component.delete()
        except ProtectedError:
            messages.error(
                request,
                f"元件「{name}」已被申请单引用，无法删除；请先处理相关申请。",
            )
            return redirect("components:component_detail", pk=pk)

        messages.success(request, f"元件「{name}」已从数据库删除")
        return redirect("components:component_list")
    return render(request, "components/component_confirm_delete.html", {"component": component})


@login_required
@require_POST
def component_bulk_delete(request):
    """批量删除元件（直接从数据库移除）。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以批量删除元件。")
    ids = [
        int(value) for value in request.POST.getlist("component_ids")
        if str(value).isdigit()
    ]
    if not ids:
        messages.warning(request, "请先勾选需要删除的元件。")
        return redirect("components:component_list")

    deleted = 0
    protected = []
    for component in Component.objects.filter(pk__in=ids):
        try:
            component.delete()
        except ProtectedError:
            protected.append(component.model_number or component.name)
        else:
            deleted += 1

    if deleted:
        messages.success(request, f"已删除 {deleted} 个元件。")
    if protected:
        names = "、".join(protected[:10])
        suffix = " 等" if len(protected) > 10 else ""
        messages.error(
            request,
            f"以下元件已被申请单引用，未删除：{names}{suffix}。",
        )
    return redirect("components:component_list")


@login_required
@require_POST
def component_price(request, pk):
    """列表页内联修改参考单价。"""
    if not is_warehouse_admin(request.user):
        return JsonResponse({
            "ok": False,
            "error": "只有仓库管理员可以修改参考单价。",
        }, status=403)
    component = get_object_or_404(Component, pk=pk)
    raw = (request.POST.get("price") or "").strip()
    try:
        price = Decimal(raw)
        if price < 0 or price >= Decimal("100000000"):
            raise InvalidOperation
        price = price.quantize(Decimal("0.0001"))
    except (InvalidOperation, ValueError):
        return JsonResponse({
            "ok": False,
            "error": "参考单价必须是 0 到 99999999.9999 之间的数字。",
        }, status=400)

    component.reference_price = price
    component.save(update_fields=["reference_price", "updated_at"])
    return JsonResponse({
        "ok": True,
        "price": f"{price:.4f}",
        "display": f"¥ {price:.4f}",
    })


@login_required
@require_POST
def component_stock(request, pk):
    """登记一笔出入库/盘点流水，并同步更新元件冗余库存字段。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以登记库存变动。")
    component = get_object_or_404(Component, pk=pk)
    form = StockAdjustForm(request.POST, component=component)

    if not form.is_valid():
        for errors in form.errors.values():
            for error in errors:
                messages.error(request, error)
        return redirect("components:component_detail", pk=component.pk)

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
        messages.error(request, str(exc))
        return redirect("components:component_detail", pk=component.pk)

    messages.success(
        request,
        f"{record.get_record_type_display()} {abs(record.quantity)} "
        f"{locked.unit} 已登记，当前库存 {locked.stock_quantity} {locked.unit}。",
    )
    return redirect("components:component_detail", pk=locked.pk)