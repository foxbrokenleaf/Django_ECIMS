from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.roles import (
    can_view_all_applications,
    is_approver as role_is_approver,
    is_ops_admin,
)

from .models import ApplyStatus
from .services import (
    APPLY_FORMS,
    APPLY_MODELS,
    APPLY_TITLES,
    ApplyError,
    review_apply as review_apply_service,
    save_new_apply,
)

PAGE_SIZE = 20

MODEL_MAP = APPLY_MODELS
TITLE_MAP = APPLY_TITLES
FORM_MAP = APPLY_FORMS
TEMPLATE_MAP = {
    "inbound":  "requisitions/inbound_list.html",
    "outbound": "requisitions/outbound_list.html",
    "damage":   "requisitions/damage_list.html",
}


def _is_approver(user):
    return role_is_approver(user)


def _display_no(apply_obj):
    """报损单优先展示关联使用申请编号，其余用自身编号。"""
    return getattr(apply_obj, "display_apply_no", apply_obj.apply_no)


def _apply_common(request, kind):
    """三种申请的公共列表 + 新建逻辑。"""
    model = MODEL_MAP[kind]

    if request.method == "POST":
        if is_ops_admin(request.user):
            raise PermissionDenied("运维管理员只读，不能新建申请。")
        form = FORM_MAP[kind](request.POST)
        if form.is_valid():
            apply_obj = save_new_apply(form, kind, request.user)
            messages.success(
                request,
                f"{TITLE_MAP[kind]} {_display_no(apply_obj)} 已提交，等待审批",
            )
            return redirect(f"requisitions:{kind}")
        messages.error(request, "请检查表单填写")
    else:
        form = FORM_MAP[kind]()

    qs = model.objects.select_related("applicant", "component", "reviewer")
    if kind == "damage":
        qs = qs.select_related("related_outbound")
    if not can_view_all_applications(request.user):
        qs = qs.filter(applicant=request.user)

    status = request.GET.get("status")
    if status in ApplyStatus.values:
        qs = qs.filter(status=status)

    page_obj = Paginator(qs, PAGE_SIZE).get_page(request.GET.get("page"))

    return render(request, TEMPLATE_MAP[kind], {
        "page_obj": page_obj,
        "is_paginated": page_obj.has_other_pages(),
        "total_count": page_obj.paginator.count,
        "statuses": ApplyStatus.choices,
        "current_status": status,
        "kind": kind,
        "title": TITLE_MAP[kind],
        "form": form,
        "is_approver": _is_approver(request.user),
    })


@login_required
def inbound(request):
    return _apply_common(request, "inbound")


@login_required
def outbound(request):
    return _apply_common(request, "outbound")


@login_required
def damage(request):
    return _apply_common(request, "damage")


@login_required
@require_POST
def cancel_apply(request, kind, pk):
    """申请人取消自己待审批的申请。"""
    if is_ops_admin(request.user):
        raise PermissionDenied("运维管理员只读，不能取消申请。")
    model = MODEL_MAP.get(kind)
    if model is None:
        messages.error(request, "未知申请类型")
        return redirect("components:component_list")

    apply_obj = get_object_or_404(model, pk=pk)
    if apply_obj.applicant_id != request.user.pk:
        raise PermissionDenied("只能取消自己的申请")
    if apply_obj.status != ApplyStatus.PENDING:
        messages.warning(request, "该申请已处理，无法取消")
        return redirect(f"requisitions:{kind}")

    apply_obj.status = ApplyStatus.CANCELED
    apply_obj.save(update_fields=["status"])
    messages.success(request, f"{_display_no(apply_obj)} 已取消")
    return redirect(f"requisitions:{kind}")


@login_required
@require_POST
def review_apply(request, kind, pk):
    """审批通过 / 驳回。通过时同步变更库存并落 StockRecord。"""
    if not _is_approver(request.user):
        raise PermissionDenied("无权审批")

    model = MODEL_MAP.get(kind)
    if model is None:
        messages.error(request, "未知申请类型")
        return redirect("components:component_list")

    qs = model.objects.select_related("component")
    if kind == "damage":
        qs = qs.select_related("related_outbound")
    apply_obj = get_object_or_404(qs, pk=pk)
    if apply_obj.status != ApplyStatus.PENDING:
        messages.warning(request, "该申请已处理，不能重复审批")
        return redirect(f"requisitions:{kind}")

    action = request.POST.get("action")  # approve / reject
    note = request.POST.get("review_note", "").strip()

    try:
        review_apply_service(apply_obj, kind, request.user, action, note)
    except ApplyError as exc:
        messages.error(request, exc.message)
        return redirect(f"requisitions:{kind}")

    messages.success(request, f"{_display_no(apply_obj)} 审批完成")
    return redirect(f"requisitions:{kind}")