"""申请单与账户类型权限测试。"""

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.roles import Role, set_role
from components.models import Category, Component

from .models import ApplyStatus, InboundApply

User = get_user_model()
PASSWORD = "test-pass-123"


class RequisitionRoleTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.normal = User.objects.create_user("req-normal", password=PASSWORD)
        cls.warehouse = User.objects.create_user("req-warehouse", password=PASSWORD)
        set_role(cls.warehouse, Role.WAREHOUSE)
        cls.ops = User.objects.create_user("req-ops", password=PASSWORD)
        set_role(cls.ops, Role.OPS)
        cls.category = Category.objects.create(name="电阻")
        cls.component = Component.objects.create(
            name="贴片电阻", model_number="REQ-R-1",
            category=cls.category, stock_quantity=10, safety_stock=2,
        )

    def test_ordinary_user_can_submit_inbound_apply(self):
        self.client.force_login(self.normal)
        response = self.client.post(
            reverse("requisitions:inbound"),
            {
                "component": self.component.pk,
                "quantity": 2,
                "reason": "补货",
            },
        )
        self.assertRedirects(response, reverse("requisitions:inbound"))
        apply_obj = InboundApply.objects.get()
        self.assertEqual(apply_obj.applicant, self.normal)
        self.assertEqual(apply_obj.status, ApplyStatus.PENDING)

    def test_ops_admin_is_read_only(self):
        apply_obj = InboundApply.objects.create(
            applicant=self.normal, component=self.component, quantity=1,
        )
        self.client.force_login(self.ops)
        list_response = self.client.get(reverse("requisitions:inbound"))
        self.assertEqual(list_response.status_code, 200)
        self.assertContains(list_response, "运维管理员为只读模式")
        self.assertNotContains(list_response, "新建申请")

        post_response = self.client.post(
            reverse("requisitions:inbound"),
            {"component": self.component.pk, "quantity": 2, "reason": "补货"},
        )
        self.assertEqual(post_response.status_code, 403)
        self.assertEqual(InboundApply.objects.count(), 1)

        cancel_response = self.client.post(
            reverse("requisitions:cancel", args=["inbound", apply_obj.pk]),
        )
        self.assertEqual(cancel_response.status_code, 403)

    def test_warehouse_admin_can_approve(self):
        apply_obj = InboundApply.objects.create(
            applicant=self.normal, component=self.component, quantity=3,
        )
        self.client.force_login(self.warehouse)
        response = self.client.post(
            reverse("requisitions:review", args=["inbound", apply_obj.pk]),
            {"action": "approve", "review_note": "同意"},
        )
        self.assertRedirects(response, reverse("requisitions:inbound"))
        apply_obj.refresh_from_db()
        self.component.refresh_from_db()
        self.assertEqual(apply_obj.status, ApplyStatus.APPROVED)
        self.assertEqual(apply_obj.reviewer, self.warehouse)
        self.assertEqual(self.component.stock_quantity, 13)
