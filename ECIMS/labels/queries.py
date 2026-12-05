"""标签模块的列表筛选逻辑（网页视图与移动端 API 共用）。"""

from django.db.models import F, Q
from django.utils.dateparse import parse_date

from components.models import (
    Category,
    Component,
    category_subtree_ids,
    component_keyword_q,
)
from components.services import find_category_by_path

from .models import LabelPrintRecord


def filter_components(request):
    """按 GET 参数筛选可打印元件，返回（queryset, 筛选条件）。"""
    qs = Component.objects.select_related(
        "category", "category__parent", "category__parent__parent",
    ).filter(is_active=True)

    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(component_keyword_q(
            keyword, extra_fields=("storage_location", "batch_number"),
        ))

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

    has_stock = request.GET.get("has_stock") == "1"
    if has_stock:
        qs = qs.filter(stock_quantity__gt=0)

    updated_from_raw = (request.GET.get("updated_from") or "").strip()
    updated_to_raw = (request.GET.get("updated_to") or "").strip()
    updated_from = parse_date(updated_from_raw)
    updated_to = parse_date(updated_to_raw)
    if updated_from:
        qs = qs.filter(updated_at__date__gte=updated_from)
    if updated_to:
        qs = qs.filter(updated_at__date__lte=updated_to)

    return qs, {
        "q": keyword,
        "category": category_id,
        "category_path": category_path,
        "mount_type": mount_type,
        "low_stock": low_stock,
        "has_stock": has_stock,
        "updated_from": updated_from_raw,
        "updated_to": updated_to_raw,
    }


def filter_print_records(request):
    """按 GET 参数筛选打印记录，返回（queryset, 筛选条件）。

    普通用户只能看到自己的记录，管理员可查看全部；列表页与 Excel 导出
    共用同一套筛选逻辑，保证导出的数据与页面显示一致。
    """
    qs = LabelPrintRecord.objects.select_related("component", "template", "operator")
    if not request.user.is_staff:
        qs = qs.filter(operator=request.user)

    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(
            Q(component_name__icontains=keyword)
            | Q(component_model__icontains=keyword)
            | Q(printer_name__icontains=keyword)
            | Q(template_name__icontains=keyword)
        )

    status = (request.GET.get("status") or "").strip()
    if status in LabelPrintRecord.Status.values:
        qs = qs.filter(status=status)

    return qs, {"q": keyword, "status": status}
