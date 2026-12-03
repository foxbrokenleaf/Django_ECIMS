"""申请单业务服务：网页端与移动端 API 共用。

把「提交申请」「审批通过/驳回」这类会改库存或跨表写入的逻辑收敛到这里，
避免网页视图和 API 各写一套。
"""

from django.db import transaction
from django.utils import timezone

from components.models import Category, Component, StockRecord
from components.services import InsufficientStock, register_stock_movement

from .forms import DamageApplyForm, InboundApplyForm, OutboundApplyForm
from .models import ApplyStatus, DamageApply, InboundApply, OutboundApply

APPLY_MODELS = {
    "inbound": InboundApply,
    "outbound": OutboundApply,
    "damage": DamageApply,
}
APPLY_FORMS = {
    "inbound": InboundApplyForm,
    "outbound": OutboundApplyForm,
    "damage": DamageApplyForm,
}
APPLY_TITLES = {
    "inbound": "入库申请",
    "outbound": "使用申请",
    "damage": "报损申请",
}
APPLY_KINDS = tuple(APPLY_MODELS)


class ApplyError(Exception):
    """申请业务校验失败，message 可直接展示给用户。"""

    def __init__(self, message, code="apply_error"):
        self.message = message
        self.code = code
        super().__init__(message)


def is_approver(user):
    return user.is_authenticated and (user.is_staff or user.is_superuser)


def display_no(apply_obj):
    """报损单优先展示关联使用申请编号，其余用自身编号。"""
    return getattr(apply_obj, "display_apply_no", apply_obj.apply_no)


def save_new_apply(form, kind, user):
    """保存一张新申请单；报损单自动继承关联使用申请的元件与数量。"""
    apply_obj = form.save(commit=False)
    apply_obj.applicant = user

    if kind == "damage" and apply_obj.related_outbound_id:
        apply_obj.component = apply_obj.related_outbound.component
        apply_obj.quantity = apply_obj.related_outbound.quantity

    apply_obj.full_clean()
    apply_obj.save()
    return apply_obj


def review_apply(apply_obj, kind, user, action, note=""):
    """审批通过/驳回；通过时按类型写入库存流水。

    业务校验失败抛出 ``ApplyError``，事务整体回滚。
    """
    if action not in ("approve", "reject"):
        raise ApplyError("无效操作", "invalid_action")

    with transaction.atomic():
        # 入库申请且未选库内元件：审批通过时先自动建档，再入库
        if kind == "inbound" and not apply_obj.component_id and action == "approve":
            default_category = (
                Category.objects.filter(code="TEMP", is_active=True).first()
                or Category.objects.filter(is_active=True).first()
            )
            if default_category is None:
                raise ApplyError(
                    "系统中没有可用品类，无法自动建档，请先在品类管理中创建",
                    "no_category",
                )

            model_number = (apply_obj.custom_model or apply_obj.custom_name)[:100]
            component, _created = Component.objects.get_or_create(
                model_number=model_number,
                manufacturer="",
                defaults={
                    "name": apply_obj.custom_name[:200],
                    "category": default_category,
                    "stock_quantity": 0,
                    "is_active": True,
                    "created_by": user,
                },
            )
            apply_obj.component = component
            apply_obj.save(update_fields=["component"])

        if action == "approve":
            delta = apply_obj.quantity if kind == "inbound" else -apply_obj.quantity
            record_type = {
                "inbound": StockRecord.RecordType.IN,
                "outbound": StockRecord.RecordType.OUT,
                "damage": StockRecord.RecordType.ADJUST,
            }[kind]
            try:
                register_stock_movement(
                    apply_obj.component,
                    record_type=record_type,
                    signed_quantity=delta,
                    unit_price=apply_obj.component.reference_price,
                    batch_number=apply_obj.component.batch_number,
                    storage_location=apply_obj.component.storage_location,
                    source_type=f"{kind}_apply",
                    source_id=apply_obj.pk,
                    remark=(
                        f"{APPLY_TITLES[kind]} {display_no(apply_obj)} 审批通过"
                        + (f"：{note}" if note else "")
                    ),
                    operator=user,
                )
            except InsufficientStock as exc:
                raise ApplyError(
                    f"库存不足：当前 {exc.component.stock_quantity}"
                    f" {exc.component.unit}，本次需要 {abs(delta)}"
                    f" {exc.component.unit}",
                    "insufficient_stock",
                ) from exc

            apply_obj.status = ApplyStatus.APPROVED
        else:
            apply_obj.status = ApplyStatus.REJECTED

        apply_obj.reviewer = user
        apply_obj.review_note = note
        apply_obj.reviewed_at = timezone.now()
        apply_obj.save(update_fields=[
            "status", "reviewer", "review_note", "reviewed_at",
        ])

    return apply_obj
