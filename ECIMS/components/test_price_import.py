"""按 UID 导入参考单价测试。"""

import io
import uuid

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook

from accounts.roles import Role, set_role

from .models import Category, Component


def create_warehouse_user(username, **extra):
    user = get_user_model().objects.create_user(
        username=username, password="test-pass-123", **extra,
    )
    set_role(user, Role.WAREHOUSE)
    return user


def build_price_file(rows):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["元件UID", "参考单价"])
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return SimpleUploadedFile(
        "prices.xlsx",
        buffer.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )


class PriceImportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="price-user", password="test-pass-123",
        )
        cls.superuser = create_warehouse_user(
            "price-root", email="price@example.com",
        )
        cls.category = Category.objects.create(name="电阻")
        cls.first = Component.objects.create(
            name="贴片电阻", model_number="PRICE-R-1",
            category=cls.category, stock_quantity=10,
            uid=uuid.UUID("11111111-1111-1111-1111-111111111111"),
        )
        cls.second = Component.objects.create(
            name="贴片电容", model_number="PRICE-C-1",
            category=cls.category, stock_quantity=20,
            uid=uuid.UUID("22222222-2222-2222-2222-222222222222"),
        )

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_import_updates_by_uid_and_reports_errors(self):
        upload = build_price_file([
            [str(self.first.uid), "1.2345"],
            [str(self.second.uid), "-1"],
            ["33333333-3333-3333-3333-333333333333", "2.0000"],
            [str(self.first.uid), "9.9999"],
        ])
        response = self.client.post(
            reverse("components:component_price_import"),
            {"file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "更新成功")
        self.assertContains(response, "1")

        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual(str(self.first.reference_price), "1.2345")
        self.assertEqual(str(self.second.reference_price), "0.0000")
        self.assertEqual(self.first.stock_quantity, 10)
        self.assertEqual(self.second.stock_quantity, 20)

    def test_template_download(self):
        response = self.client.get(
            reverse("components:component_price_import_template"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])

    def test_normal_user_cannot_import(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("components:component_price_import"),
        )
        self.assertEqual(response.status_code, 403)

    def test_missing_headers_rejected(self):
        workbook = Workbook()
        workbook.active.append(["UID"])
        buffer = io.BytesIO()
        workbook.save(buffer)
        upload = SimpleUploadedFile(
            "bad.xlsx", buffer.getvalue(),
            content_type=(
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        )
        response = self.client.post(
            reverse("components:component_price_import"),
            {"file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "缺少表头")
