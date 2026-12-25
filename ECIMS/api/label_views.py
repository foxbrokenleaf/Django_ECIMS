"""API：元件标签清单 Excel 导出。

标签打印功能已移除，保留 `/api/v1/labels/export/components/` 导出接口。
"""

from django.views.decorators.csrf import csrf_exempt

from accounts.roles import can_export_labels
from components.models import Component
from labels.exports import build_component_workbook, export_filename, xlsx_response
from labels.queries import filter_components

from .auth import api_auth_required
from .utils import api_methods, forbidden_response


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
    if not can_export_labels(request.user):
        return forbidden_response("只有仓库管理员和运维管理员可以导出标签。")
    return _export_components(request)
