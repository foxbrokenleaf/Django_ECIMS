"""API：入库/使用/报损申请接口。"""

from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.views.decorators.csrf import csrf_exempt

from accounts.roles import can_view_all_applications, is_approver, is_ops_admin
from requisitions.models import ApplyStatus
from requisitions.services import (
    APPLY_FORMS,
    APPLY_MODELS,
    APPLY_TITLES,
    ApplyError,
    review_apply,
    save_new_apply,
)

from .auth import api_auth_required
from .serializers import requisition_payload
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


def _kind_model(kind):
    return APPLY_MODELS.get(kind)


def _apply_queryset(kind, model):
    qs = model.objects.select_related("applicant", "component", "reviewer")
    if kind == "damage":
        qs = qs.select_related("related_outbound")
    return qs


@csrf_exempt
@api_methods(["GET", "POST"])
@api_auth_required
def apply_list(request, kind):
    """申请列表（GET）与提交申请（POST）。"""
    model = _kind_model(kind)
    if model is None:
        return error_response("未知申请类型。", 404, "not_found")

    if request.method == "POST":
        if is_ops_admin(request.user):
            return forbidden_response("运维管理员只读，不能新建申请。")
        payload = parse_body(request)
        if payload is None:
            return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

        form = APPLY_FORMS[kind](payload)
        if not form.is_valid():
            return validation_error_response(form)

        try:
            apply_obj = save_new_apply(form, kind, request.user)
        except ValidationError as exc:
            return error_response(
                "；".join(exc.messages), 400, "validation_error",
            )

        apply_obj = _apply_queryset(kind, model).get(pk=apply_obj.pk)
        return json_response(requisition_payload(apply_obj), status=201)

    qs = _apply_queryset(kind, model)
    if not can_view_all_applications(request.user):
        qs = qs.filter(applicant=request.user)

    status_filter = (request.GET.get("status") or "").strip()
    if status_filter in ApplyStatus.values:
        qs = qs.filter(status=status_filter)

    paginator = Paginator(qs, requested_page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return json_response({
        **paginated(
            paginator, page_obj,
            [requisition_payload(item) for item in page_obj],
        ),
        "kind": kind,
        "title": APPLY_TITLES[kind],
        "statuses": [
            {"value": value, "label": label}
            for value, label in ApplyStatus.choices
        ],
    })


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def apply_detail(request, kind, pk):
    model = _kind_model(kind)
    if model is None:
        return error_response("未知申请类型。", 404, "not_found")

    apply_obj = _apply_queryset(kind, model).filter(pk=pk).first()
    if apply_obj is None:
        return error_response("申请单不存在。", 404, "not_found")
    if not can_view_all_applications(request.user) and apply_obj.applicant_id != request.user.pk:
        return forbidden_response("只能查看自己的申请。")
    return json_response(requisition_payload(apply_obj))


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def apply_cancel(request, kind, pk):
    """申请人取消自己待审批的申请。"""
    if is_ops_admin(request.user):
        return forbidden_response("运维管理员只读，不能取消申请。")
    model = _kind_model(kind)
    if model is None:
        return error_response("未知申请类型。", 404, "not_found")

    apply_obj = _apply_queryset(kind, model).filter(pk=pk).first()
    if apply_obj is None:
        return error_response("申请单不存在。", 404, "not_found")
    if apply_obj.applicant_id != request.user.pk:
        return forbidden_response("只能取消自己的申请。")
    if apply_obj.status != ApplyStatus.PENDING:
        return error_response("该申请已处理，无法取消。", 400, "invalid_status")

    apply_obj.status = ApplyStatus.CANCELED
    apply_obj.save(update_fields=["status"])
    return json_response({
        "detail": "申请已取消。",
        "apply": requisition_payload(apply_obj),
    })


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def apply_review(request, kind, pk):
    """审批通过/驳回；通过时同步库存（与网页端一致）。"""
    if not is_approver(request.user):
        return forbidden_response("无权审批。")

    model = _kind_model(kind)
    if model is None:
        return error_response("未知申请类型。", 404, "not_found")

    apply_obj = _apply_queryset(kind, model).filter(pk=pk).first()
    if apply_obj is None:
        return error_response("申请单不存在。", 404, "not_found")
    if apply_obj.status != ApplyStatus.PENDING:
        return error_response("该申请已处理，不能重复审批。", 400, "invalid_status")

    payload = parse_body(request)
    if payload is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    action = (payload.get("action") or "").strip()
    note = (payload.get("review_note") or "").strip()

    try:
        review_apply(apply_obj, kind, request.user, action, note)
    except ApplyError as exc:
        return error_response(exc.message, 400, exc.code)

    apply_obj = _apply_queryset(kind, model).get(pk=apply_obj.pk)
    return json_response({
        "detail": "审批完成。",
        "apply": requisition_payload(apply_obj),
    })
