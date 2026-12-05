"""移动端 API 测试：认证、元件查询、品类、库存流水与出入库。"""

import io
import json
import uuid
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from openpyxl import Workbook, load_workbook

from assistant.services import AIConfigError
from boms.importers import BOM_HEADERS
from boms.models import Bom
from components.importers import IMPORT_HEADERS
from components.models import Category, Component, StockRecord
from labels.models import LabelPrintRecord, LabelTemplate
from requisitions.models import ApplyStatus, InboundApply, OutboundApply

from .models import ApiToken

User = get_user_model()


def build_bom_file(rows, filename="bom.xlsx"):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(BOM_HEADERS)
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return SimpleUploadedFile(
        filename,
        buffer.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )


def build_xml_file(content, filename="lcsc-bom.xml"):
    return SimpleUploadedFile(
        filename, content.encode("utf-8"), content_type="application/xml",
    )


def build_import_file(rows, filename="components.xlsx"):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(IMPORT_HEADERS)
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return SimpleUploadedFile(
        filename,
        buffer.getvalue(),
        content_type=(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ),
    )


def import_row(**overrides):
    values = {
        "name": "API 导入电阻", "model_number": "API-IMP-1", "category": "电阻",
        "manufacturer": "Yageo", "package": "0603", "mount_type": "贴片",
        "value": "1kΩ", "unit": "个", "safety_stock": 5, "initial_stock": 10,
        "price": "0.0100",
    }
    values.update(overrides)
    return [
        values["name"], values["model_number"], values["category"], "",
        values["manufacturer"], values["package"], values["mount_type"],
        values["value"], "", "", "", values["unit"], values["safety_stock"],
        values["initial_stock"], "", "", values["price"], "", "", "{}", "",
    ]


class ApiTestBase(TestCase):
    """公共测试数据与登录辅助。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="api-user", password="test-pass-123",
        )
        cls.superuser = User.objects.create_superuser(
            username="api-root", email="root@example.com", password="test-pass-123",
        )
        cls.category = Category.objects.create(name="电阻", code="RES-API")
        cls.component = Component.objects.create(
            name="贴片电阻 10kΩ", model_number="RC0603-10K",
            category=cls.category, manufacturer="Yageo", package="0603",
            value="10kΩ", stock_quantity=50, safety_stock=20, unit="个",
        )
        cls.other_component = Component.objects.create(
            name="贴片电容 100nF", model_number="CC0603-100N",
            category=cls.category, stock_quantity=5, safety_stock=20, unit="个",
        )

    def login(self, username="api-user", password="test-pass-123"):
        return self.client.post(
            reverse("api:login"),
            data=json.dumps({"username": username, "password": password}),
            content_type="application/json",
        )

    def obtain_token(self, username="api-user", password="test-pass-123"):
        response = self.login(username=username, password=password)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["token"]

    def auth_headers(self, token):
        return {"Authorization": f"Bearer {token}"}

    def json_request(self, method, name, payload=None, token=None,
                     args=None, query=None):
        """发 JSON 请求的小工具：method 取 get/post/patch/put/delete。"""
        kwargs = {}
        if token:
            kwargs["headers"] = self.auth_headers(token)
        if query is not None:
            kwargs["data"] = query
        if payload is not None:
            kwargs["data"] = json.dumps(payload)
            kwargs["content_type"] = "application/json"
        return getattr(self.client, method)(
            reverse(name, args=args or []), **kwargs,
        )


class ApiAuthTests(ApiTestBase):
    def test_login_returns_token_and_user(self):
        response = self.login()
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["token"])
        self.assertEqual(payload["token_type"], "Bearer")
        self.assertEqual(payload["user"]["username"], "api-user")
        self.assertIsNotNone(payload["expires_at"])

        token = ApiToken.objects.get()
        self.assertEqual(token.user, self.user)
        self.assertNotEqual(token.key_hash, payload["token"])
        self.assertEqual(token.key_hash, ApiToken.hash_key(payload["token"]))

    def test_login_rejects_bad_password(self):
        response = self.login(password="wrong-password")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "invalid_credentials")

    def test_login_rejects_inactive_user(self):
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.login()
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "invalid_credentials")

    def test_login_requires_credentials(self):
        response = self.client.post(
            reverse("api:login"), data=json.dumps({}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "missing_credentials")

    def test_login_rejects_invalid_json(self):
        response = self.client.post(
            reverse("api:login"), data="{not json",
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_json")

    def test_me_requires_token(self):
        response = self.client.get(reverse("api:me"))
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["code"], "unauthorized")
        self.assertEqual(response["WWW-Authenticate"], "Bearer")

    def test_me_returns_current_user(self):
        token = self.obtain_token()
        response = self.client.get(reverse("api:me"), headers=self.auth_headers(token))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["username"], "api-user")

    def test_token_scheme_is_case_insensitive(self):
        token = self.obtain_token()
        response = self.client.get(
            reverse("api:me"),
            headers={"Authorization": f"bearer {token}"},
        )
        self.assertEqual(response.status_code, 200)

    def test_expired_token_rejected(self):
        token, raw_key = ApiToken.issue(self.user)
        token.expires_at = timezone.now() - timedelta(minutes=1)
        token.save(update_fields=["expires_at"])

        response = self.client.get(reverse("api:me"), headers=self.auth_headers(raw_key))
        self.assertEqual(response.status_code, 401)

    def test_inactive_user_token_rejected(self):
        token, raw_key = ApiToken.issue(self.user)
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])

        response = self.client.get(reverse("api:me"), headers=self.auth_headers(raw_key))
        self.assertEqual(response.status_code, 401)

    def test_logout_revokes_token(self):
        token = self.obtain_token()
        response = self.client.post(
            reverse("api:logout"), headers=self.auth_headers(token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(ApiToken.objects.exists())

        response = self.client.get(reverse("api:me"), headers=self.auth_headers(token))
        self.assertEqual(response.status_code, 401)

    def test_method_not_allowed_returns_json(self):
        response = self.client.get(reverse("api:login"))
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response.json()["code"], "method_not_allowed")

    def test_api_root(self):
        response = self.client.get(reverse("api:root"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["version"], "v1")


class CategoryApiTests(ApiTestBase):
    def setUp(self):
        self.token = self.obtain_token()

    def test_category_list(self):
        response = self.client.get(
            reverse("api:category_list"), headers=self.auth_headers(self.token),
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["results"][0]["full_path"], "电阻")

    def test_category_list_requires_auth(self):
        response = self.client.get(reverse("api:category_list"))
        self.assertEqual(response.status_code, 401)


class ComponentApiTests(ApiTestBase):
    def setUp(self):
        self.token = self.obtain_token()

    def get(self, name, **params):
        return self.client.get(
            reverse(name, args=params.pop("args", [])),
            data=params,
            headers=self.auth_headers(self.token),
        )

    def test_component_list_paginated(self):
        response = self.get("api:component_list")
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["count"], 2)
        self.assertEqual(payload["pages"], 1)
        self.assertEqual(payload["page_size"], 20)
        self.assertEqual(len(payload["results"]), 2)
        self.assertIn(
            str(self.component.uid),
            [item["uid"] for item in payload["results"]],
        )

    def test_component_list_search_by_uid(self):
        response = self.get("api:component_list", q=str(self.component.uid))
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["results"][0]["name"], "贴片电阻 10kΩ")

    def test_component_list_filter_category_subtree(self):
        child = Category.objects.create(
            name="贴片电阻", code="RES-API-SMD", parent=self.category,
        )
        component = Component.objects.create(
            name="子品类元件", model_number="CHILD-1", category=child,
        )

        response = self.get("api:component_list", category=self.category.pk)
        payload = response.json()
        self.assertEqual(payload["count"], 3)
        self.assertIn(component.pk, [item["id"] for item in payload["results"]])

    def test_component_list_low_stock(self):
        response = self.get("api:component_list", low_stock="1")
        payload = response.json()
        self.assertEqual(payload["count"], 1)
        self.assertEqual(payload["results"][0]["id"], self.other_component.pk)

    def test_component_list_page_size(self):
        response = self.get("api:component_list", page_size=1)
        payload = response.json()
        self.assertEqual(payload["page_size"], 1)
        self.assertEqual(payload["pages"], 2)
        self.assertEqual(len(payload["results"]), 1)

    def test_component_detail(self):
        StockRecord.objects.create(
            component=self.component,
            record_type=StockRecord.RecordType.IN,
            quantity=10,
            quantity_after=60,
            operator=self.user,
            remark="首次入库",
        )
        response = self.get("api:component_detail", args=[self.component.pk])
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["model_number"], "RC0603-10K")
        self.assertEqual(payload["category"]["full_path"], "电阻")
        self.assertEqual(payload["stock_quantity"], 50)
        self.assertEqual(payload["stock_records"][0]["remark"], "首次入库")

    def test_component_detail_not_found(self):
        response = self.get("api:component_detail", args=[999999])
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "not_found")

    def test_component_by_uid(self):
        response = self.get("api:component_by_uid", args=[self.component.uid])
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["id"], self.component.pk)
        self.assertEqual(payload["uid"], str(self.component.uid))

    def test_component_by_uid_not_found(self):
        response = self.get("api:component_by_uid", args=[uuid.uuid4()])
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "not_found")

    def test_component_by_uid_invalid_format(self):
        response = self.get("api:component_by_uid", args=["not-a-uuid"])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_uid")

    def test_component_list_requires_auth(self):
        response = self.client.get(reverse("api:component_list"))
        self.assertEqual(response.status_code, 401)


class StockApiTests(ApiTestBase):
    def setUp(self):
        self.token = self.obtain_token()

    def post_stock(self, payload, component=None):
        component = component or self.component
        return self.client.post(
            reverse("api:component_stock", args=[component.pk]),
            data=json.dumps(payload),
            content_type="application/json",
            headers=self.auth_headers(self.token),
        )

    def test_stock_in_updates_quantity_and_creates_record(self):
        response = self.post_stock({
            "record_type": "IN", "quantity": 10, "remark": "补货",
        })
        payload = response.json()

        self.assertEqual(response.status_code, 201)
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 60)
        self.assertEqual(payload["record"]["quantity"], 10)
        self.assertEqual(payload["record"]["quantity_after"], 60)
        self.assertEqual(payload["component"]["stock_quantity"], 60)

        record = self.component.stock_records.get()
        self.assertEqual(record.remark, "补货")
        self.assertEqual(record.operator, self.user)

    def test_stock_out_stores_negative_quantity(self):
        response = self.post_stock({"record_type": "OUT", "quantity": 5})
        self.assertEqual(response.status_code, 201)
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 45)
        self.assertEqual(self.component.stock_records.get().quantity, -5)

    def test_stock_out_cannot_exceed_quantity(self):
        response = self.post_stock({"record_type": "OUT", "quantity": 999})
        payload = response.json()

        self.assertEqual(response.status_code, 400)
        self.assertEqual(payload["code"], "insufficient_stock")
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 50)
        self.assertFalse(self.component.stock_records.exists())

    def test_stock_adjust_accepts_negative_quantity(self):
        response = self.post_stock({"record_type": "ADJUST", "quantity": -3})
        self.assertEqual(response.status_code, 201)
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 47)
        self.assertEqual(self.component.stock_records.get().quantity, -3)

    def test_stock_requires_positive_quantity_for_in(self):
        response = self.post_stock({"record_type": "IN", "quantity": -1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "validation_error")
        self.assertTrue(response.json()["errors"])

    def test_stock_rejects_zero_quantity(self):
        response = self.post_stock({"record_type": "IN", "quantity": 0})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(response.json()["errors"])

    def test_stock_rejects_unknown_record_type(self):
        response = self.post_stock({"record_type": "XX", "quantity": 1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("record_type", response.json()["errors"])

    def test_stock_accepts_form_encoded_body(self):
        response = self.client.post(
            reverse("api:component_stock", args=[self.component.pk]),
            {"record_type": "IN", "quantity": 5},
            headers=self.auth_headers(self.token),
        )
        self.assertEqual(response.status_code, 201)
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 55)

    def test_stock_component_not_found(self):
        response = self.client.post(
            reverse("api:component_stock", args=[999999]),
            data=json.dumps({"record_type": "IN", "quantity": 1}),
            content_type="application/json",
            headers=self.auth_headers(self.token),
        )
        self.assertEqual(response.status_code, 404)

    def test_stock_records_paginated(self):
        for index in range(3):
            StockRecord.objects.create(
                component=self.component,
                record_type=StockRecord.RecordType.IN,
                quantity=1,
                quantity_after=50 + index,
                operator=self.user,
            )
        response = self.client.get(
            reverse("api:component_stock_records", args=[self.component.pk]),
            {"page_size": 2},
            headers=self.auth_headers(self.token),
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["count"], 3)
        self.assertEqual(len(payload["results"]), 2)

    def test_stock_requires_auth(self):
        response = self.client.post(
            reverse("api:component_stock", args=[self.component.pk]),
            data=json.dumps({"record_type": "IN", "quantity": 1}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)


class ComponentWriteApiTests(ApiTestBase):
    """元件/品类的新增、编辑、删除接口。"""

    def setUp(self):
        self.super_token = self.obtain_token("api-root")

    def payload(self, **overrides):
        data = {
            "name": "新元件",
            "model_number": "NEW-API-1",
            "category": self.category.pk,
            "mount_type": "THT",
            "value": "4.7kΩ",
            "safety_stock": 5,
            "unit": "个",
            "reference_price": "0.0200",
            "extra_specs": {"温度系数": "±50ppm"},
        }
        data.update(overrides)
        return data

    def test_create_component_with_initial_stock_and_uid(self):
        manual_uid = "99999999-8888-7777-6666-555555555555"
        response = self.json_request(
            "post", "api:component_create",
            self.payload(uid=manual_uid, initial_stock=12),
            token=self.super_token,
        )
        payload = response.json()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["uid"], manual_uid)
        self.assertEqual(payload["stock_quantity"], 12)
        self.assertEqual(payload["extra_specs"], {"温度系数": "±50ppm"})
        self.assertEqual(payload["created_by"], "api-root")

        component = Component.objects.get(pk=payload["id"])
        record = component.stock_records.get()
        self.assertEqual(record.quantity, 12)
        self.assertEqual(record.record_type, StockRecord.RecordType.IN)

    def test_create_component_generates_uid_when_blank(self):
        response = self.json_request(
            "post", "api:component_create",
            self.payload(uid=""), token=self.super_token,
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["uid"])

    def test_create_component_requires_superuser(self):
        response = self.json_request(
            "post", "api:component_create",
            self.payload(), token=self.obtain_token(),
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["code"], "forbidden")

    def test_create_component_validation_errors(self):
        response = self.json_request(
            "post", "api:component_create",
            self.payload(name=""), token=self.super_token,
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.json()["errors"])

    def test_create_component_with_category_path(self):
        response = self.json_request(
            "post", "api:component_create",
            self.payload(
                model_number="AUTO-API-1",
                category="",
                category_path="API 无源/API 二极管",
            ),
            token=self.super_token,
        )
        self.assertEqual(response.status_code, 201)
        component = Component.objects.get(pk=response.json()["id"])
        self.assertEqual(component.category.full_path, "API 无源/API 二极管")

    def test_edit_component_category_by_id(self):
        new_category = Category.objects.create(name="API 新品类")
        response = self.json_request(
            "patch", "api:component_edit",
            {"category": new_category.pk},
            token=self.super_token, args=[self.component.pk],
        )
        self.assertEqual(response.status_code, 200)
        self.component.refresh_from_db()
        self.assertEqual(self.component.category, new_category)

    def test_edit_component_partial_update(self):
        original_uid = self.component.uid
        response = self.json_request(
            "patch", "api:component_edit",
            {"name": "改名后的电阻", "stock_quantity": 999},
            token=self.obtain_token(), args=[self.component.pk],
        )
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["name"], "改名后的电阻")
        self.assertEqual(payload["model_number"], "RC0603-10K")
        self.assertEqual(payload["stock_quantity"], 50)
        self.assertEqual(payload["uid"], str(original_uid))

    def test_edit_component_uid_cannot_change(self):
        response = self.json_request(
            "patch", "api:component_edit",
            {"uid": "99999999-8888-7777-6666-555555555555"},
            token=self.obtain_token(), args=[self.component.pk],
        )
        self.assertEqual(response.status_code, 200)
        self.component.refresh_from_db()
        self.assertEqual(response.json()["uid"], str(self.component.uid))

    def test_delete_component_removes_from_database(self):
        response = self.json_request(
            "post", "api:component_delete", {},
            token=self.obtain_token(), args=[self.component.pk],
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Component.objects.filter(pk=self.component.pk).exists())

    def test_delete_component_protected_by_apply(self):
        InboundApply.objects.create(
            applicant=self.user, component=self.component, quantity=1,
        )
        response = self.json_request(
            "post", "api:component_delete", {},
            token=self.obtain_token(), args=[self.component.pk],
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "protected")
        self.assertTrue(Component.objects.filter(pk=self.component.pk).exists())

    def test_import_components(self):
        upload = build_import_file([import_row()])
        response = self.client.post(
            reverse("api:component_import"),
            {"file": upload},
            headers=self.auth_headers(self.super_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["created"], 1)

        component = Component.objects.get(model_number="API-IMP-1")
        self.assertEqual(component.category, self.category)
        self.assertEqual(component.stock_quantity, 10)
        self.assertEqual(component.stock_records.get().quantity, 10)

    def test_import_requires_superuser(self):
        upload = build_import_file([import_row()])
        response = self.client.post(
            reverse("api:component_import"),
            {"file": upload},
            headers=self.auth_headers(self.obtain_token()),
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Component.objects.filter(model_number="API-IMP-1").exists())

    def test_import_template_downloads(self):
        response = self.client.get(
            reverse("api:component_import_template"),
            headers=self.auth_headers(self.super_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "spreadsheetml", response["Content-Type"],
        )

    def test_bulk_delete_components(self):
        response = self.json_request(
            "post", "api:component_bulk_delete",
            {"ids": [self.component.pk]},
            token=self.obtain_token(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["deleted"], 1)
        self.assertFalse(Component.objects.filter(pk=self.component.pk).exists())


class CategoryWriteApiTests(ApiTestBase):
    def setUp(self):
        self.super_token = self.obtain_token("api-root")

    def test_create_category_and_detail(self):
        response = self.json_request(
            "post", "api:category_create",
            {"name": "贴片电阻", "parent": self.category.pk},
            token=self.super_token,
        )
        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["parent_id"], self.category.pk)
        self.assertTrue(payload["code"].startswith("CAT-"))

        detail = self.json_request(
            "get", "api:category_detail",
            token=self.obtain_token(), args=[payload["id"]],
        ).json()
        self.assertEqual(detail["children"], [])
        self.assertEqual(detail["components"], [])

    def test_create_category_requires_superuser(self):
        response = self.json_request(
            "post", "api:category_create",
            {"name": "无权限"},
            token=self.obtain_token(),
        )
        self.assertEqual(response.status_code, 403)

    def test_category_code_auto_generated_and_unique(self):
        first = self.json_request(
            "post", "api:category_create",
            {"name": "自动编码 A"}, token=self.super_token,
        ).json()
        second = self.json_request(
            "post", "api:category_create",
            {"name": "自动编码 B"}, token=self.super_token,
        ).json()

        self.assertTrue(first["code"].startswith("CAT-"))
        self.assertTrue(second["code"].startswith("CAT-"))
        self.assertNotEqual(first["code"], second["code"])

    def test_edit_category_ignores_code(self):
        original_code = self.category.code
        response = self.json_request(
            "patch", "api:category_edit",
            {"code": "MANUAL-CODE"},
            token=self.super_token, args=[self.category.pk],
        )
        self.assertEqual(response.status_code, 200)
        self.category.refresh_from_db()
        self.assertEqual(self.category.code, original_code)

    def test_bulk_create_subcategories(self):
        response = self.json_request(
            "post", "api:category_bulk_create",
            {"parent": self.category.pk, "names": ["0603", "0805"]},
            token=self.super_token,
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["total"], 2)
        self.assertEqual(len(payload["created"]), 2)
        for item in payload["created"]:
            self.assertEqual(item["parent_id"], self.category.pk)
            self.assertTrue(item["code"].startswith("CAT-"))

    def test_bulk_create_skips_existing(self):
        Category.objects.create(name="0603", parent=self.category)
        response = self.json_request(
            "post", "api:category_bulk_create",
            {"parent": self.category.pk, "names": ["0603", "0805"]},
            token=self.super_token,
        )
        payload = response.json()
        self.assertEqual(len(payload["created"]), 1)
        self.assertEqual(payload["skipped"], ["0603"])

    def test_bulk_create_requires_superuser(self):
        response = self.json_request(
            "post", "api:category_bulk_create",
            {"parent": self.category.pk, "names": ["0603"]},
            token=self.obtain_token(),
        )
        self.assertEqual(response.status_code, 403)

    def test_edit_category_rejects_cycle(self):
        child = Category.objects.create(
            name="子品类", code="CHILD-API", parent=self.category,
        )
        response = self.json_request(
            "patch", "api:category_edit",
            {"parent": child.pk},
            token=self.super_token, args=[self.category.pk],
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "invalid_parent")

    def test_delete_category_is_hard(self):
        child = Category.objects.create(
            name="待删除品类", code="DEL-API", parent=self.category,
        )
        response = self.json_request(
            "post", "api:category_delete", {},
            token=self.super_token, args=[child.pk],
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Category.objects.filter(pk=child.pk).exists())

    def test_delete_category_with_children_is_blocked(self):
        child = Category.objects.create(
            name="阻止删除的子品类", code="DEL-API-CHILD", parent=self.category,
        )
        response = self.json_request(
            "post", "api:category_delete", {},
            token=self.super_token, args=[self.category.pk],
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "category_not_empty")
        self.assertTrue(Category.objects.filter(pk=child.pk).exists())

    def test_delete_category_with_components_is_blocked(self):
        response = self.json_request(
            "post", "api:category_delete", {},
            token=self.super_token, args=[self.category.pk],
        )
        self.assertEqual(response.status_code, 409)
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())


class RequisitionApiTests(ApiTestBase):
    def setUp(self):
        self.user_token = self.obtain_token()
        self.super_token = self.obtain_token("api-root")

    def create_inbound(self, token=None, **overrides):
        payload = {
            "component": self.component.pk,
            "quantity": 5,
            "reason": "补货",
        }
        payload.update(overrides)
        return self.json_request(
            "post", "api:requisition_list", payload,
            token=token or self.user_token, args=["inbound"],
        )

    def test_create_inbound_apply(self):
        response = self.create_inbound()
        payload = response.json()

        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["kind"], "inbound")
        self.assertEqual(payload["status"], ApplyStatus.PENDING)
        self.assertTrue(payload["apply_no"].startswith("IN-"))
        self.assertEqual(payload["applicant"], "api-user")

    def test_list_only_shows_own_applies_for_normal_user(self):
        self.create_inbound()
        InboundApply.objects.create(
            applicant=self.superuser, component=self.component, quantity=1,
        )

        response = self.json_request(
            "get", "api:requisition_list",
            token=self.user_token, args=["inbound"],
        )
        self.assertEqual(response.json()["count"], 1)

        response = self.json_request(
            "get", "api:requisition_list",
            token=self.super_token, args=["inbound"],
        )
        self.assertEqual(response.json()["count"], 2)

    def test_cancel_own_pending_apply(self):
        apply_obj = InboundApply.objects.create(
            applicant=self.user, component=self.component, quantity=1,
        )
        response = self.json_request(
            "post", "api:requisition_cancel", {},
            token=self.user_token, args=["inbound", apply_obj.pk],
        )
        self.assertEqual(response.status_code, 200)
        apply_obj.refresh_from_db()
        self.assertEqual(apply_obj.status, ApplyStatus.CANCELED)

    def test_cannot_cancel_other_users_apply(self):
        apply_obj = InboundApply.objects.create(
            applicant=self.superuser, component=self.component, quantity=1,
        )
        response = self.json_request(
            "post", "api:requisition_cancel", {},
            token=self.user_token, args=["inbound", apply_obj.pk],
        )
        self.assertEqual(response.status_code, 403)

    def test_review_requires_approver(self):
        apply_obj = InboundApply.objects.create(
            applicant=self.user, component=self.component, quantity=1,
        )
        response = self.json_request(
            "post", "api:requisition_review", {"action": "approve"},
            token=self.user_token, args=["inbound", apply_obj.pk],
        )
        self.assertEqual(response.status_code, 403)

    def test_approve_inbound_updates_stock(self):
        apply_obj = InboundApply.objects.create(
            applicant=self.user, component=self.component, quantity=5,
        )
        response = self.json_request(
            "post", "api:requisition_review", {"action": "approve"},
            token=self.super_token, args=["inbound", apply_obj.pk],
        )
        self.assertEqual(response.status_code, 200)

        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 55)
        apply_obj.refresh_from_db()
        self.assertEqual(apply_obj.status, ApplyStatus.APPROVED)
        record = self.component.stock_records.get(source_id=apply_obj.pk)
        self.assertEqual(record.source_type, "inbound_apply")
        self.assertEqual(record.quantity, 5)

    def test_approve_inbound_custom_creates_component(self):
        response = self.create_inbound(
            component=None, custom_name="自定义芯片",
            custom_model="CUSTOM-API-1", quantity=7,
        )
        self.assertEqual(response.status_code, 201)
        apply_id = response.json()["id"]

        response = self.json_request(
            "post", "api:requisition_review", {"action": "approve"},
            token=self.super_token, args=["inbound", apply_id],
        )
        self.assertEqual(response.status_code, 200)

        component = Component.objects.get(model_number="CUSTOM-API-1")
        self.assertEqual(component.name, "自定义芯片")
        self.assertEqual(component.stock_quantity, 7)
        self.assertEqual(component.stock_records.get().quantity, 7)

    def test_reject_does_not_change_stock(self):
        apply_obj = InboundApply.objects.create(
            applicant=self.user, component=self.component, quantity=5,
        )
        response = self.json_request(
            "post", "api:requisition_review",
            {"action": "reject", "review_note": "不需要"},
            token=self.super_token, args=["inbound", apply_obj.pk],
        )
        self.assertEqual(response.status_code, 200)
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 50)
        apply_obj.refresh_from_db()
        self.assertEqual(apply_obj.status, ApplyStatus.REJECTED)

    def test_approve_outbound_deducts_stock(self):
        response = self.json_request(
            "post", "api:requisition_list",
            {"component": self.component.pk, "quantity": 10, "purpose": "研发"},
            token=self.user_token, args=["outbound"],
        )
        apply_id = response.json()["id"]

        response = self.json_request(
            "post", "api:requisition_review", {"action": "approve"},
            token=self.super_token, args=["outbound", apply_id],
        )
        self.assertEqual(response.status_code, 200)
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 40)

    def test_insufficient_stock_on_approval(self):
        apply_obj = OutboundApply.objects.create(
            applicant=self.user, component=self.component, quantity=10,
        )
        self.component.stock_quantity = 3
        self.component.save(update_fields=["stock_quantity"])

        response = self.json_request(
            "post", "api:requisition_review", {"action": "approve"},
            token=self.super_token, args=["outbound", apply_obj.pk],
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "insufficient_stock")
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 3)
        self.assertFalse(self.component.stock_records.exists())

    def test_damage_apply_inherits_outbound_and_deducts(self):
        response = self.json_request(
            "post", "api:requisition_list",
            {"component": self.component.pk, "quantity": 10, "purpose": "测试"},
            token=self.user_token, args=["outbound"],
        )
        outbound_id = response.json()["id"]
        self.json_request(
            "post", "api:requisition_review", {"action": "approve"},
            token=self.super_token, args=["outbound", outbound_id],
        )
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 40)

        response = self.json_request(
            "post", "api:requisition_list",
            {"related_outbound": outbound_id, "reason": "损坏"},
            token=self.user_token, args=["damage"],
        )
        self.assertEqual(response.status_code, 201)
        damage = response.json()
        self.assertEqual(damage["component"]["id"], self.component.pk)
        self.assertEqual(damage["quantity"], 10)

        response = self.json_request(
            "post", "api:requisition_review", {"action": "approve"},
            token=self.super_token, args=["damage", damage["id"]],
        )
        self.assertEqual(response.status_code, 200)
        self.component.refresh_from_db()
        self.assertEqual(self.component.stock_quantity, 30)


class UserApiTests(ApiTestBase):
    def setUp(self):
        self.super_token = self.obtain_token("api-root")

    def test_user_list_requires_superuser(self):
        response = self.json_request(
            "get", "api:user_list", token=self.obtain_token(),
        )
        self.assertEqual(response.status_code, 403)

    def test_user_list_for_superuser(self):
        response = self.json_request(
            "get", "api:user_list", token=self.super_token,
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(payload["count"], 2)

    def test_create_user_and_login(self):
        response = self.json_request(
            "post", "api:user_list",
            {"username": "mobile-user", "password": "mobile-pass-123"},
            token=self.super_token,
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["username"], "mobile-user")

        login = self.login("mobile-user", "mobile-pass-123")
        self.assertEqual(login.status_code, 200)

    def test_create_user_duplicate_name(self):
        response = self.json_request(
            "post", "api:user_list",
            {"username": "api-user", "password": "mobile-pass-123"},
            token=self.super_token,
        )
        self.assertEqual(response.status_code, 400)

    def test_create_superuser(self):
        response = self.json_request(
            "post", "api:superuser_create",
            {"username": "mobile-root", "password": "mobile-pass-123",
             "email": "root@example.com"},
            token=self.super_token,
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["is_superuser"])

    def test_dashboard(self):
        response = self.json_request(
            "get", "api:dashboard", token=self.super_token,
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(payload["user_count"], 2)
        self.assertTrue(payload["managed_users"])


@override_settings(DTPWEB_DRY_RUN=True)
class LabelApiTests(ApiTestBase):
    def setUp(self):
        self.super_token = self.obtain_token("api-root")
        self.user_token = self.obtain_token()

    def create_template(self, **overrides):
        payload = {
            "name": "API 标签模板",
            "width_mm": "40.0",
            "height_mm": "30.0",
        }
        payload.update(overrides)
        return self.json_request(
            "post", "api:label_template_create", payload,
            token=self.super_token,
        )

    def test_create_template(self):
        response = self.create_template()
        payload = response.json()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["name"], "API 标签模板")
        self.assertEqual(payload["width_mm"], "40.0")
        self.assertFalse(payload["is_default"])

    def test_create_template_requires_superuser(self):
        response = self.json_request(
            "post", "api:label_template_create",
            {"name": "无权限模板"}, token=self.user_token,
        )
        self.assertEqual(response.status_code, 403)

    def test_edit_and_toggle_template(self):
        template_id = self.create_template().json()["id"]

        response = self.json_request(
            "patch", "api:label_template_edit",
            {"width_mm": "50.0"}, token=self.super_token,
            args=[template_id],
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["width_mm"], "50.0")

        response = self.json_request(
            "post", "api:label_template_toggle", {},
            token=self.super_token, args=[template_id],
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["template"]["is_active"])

    def test_printer_list(self):
        response = self.json_request(
            "get", "api:label_printers", token=self.user_token,
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["service_available"])
        self.assertTrue(payload["printers"])

    def test_label_print_creates_records(self):
        template = LabelTemplate.objects.create(
            name="打印模板", width_mm=40, height_mm=30, is_default=True,
        )
        response = self.json_request(
            "post", "api:label_print",
            {"components": [self.component.pk], "template": template.pk,
             "copies": 2},
            token=self.user_token,
        )
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["label_count"], 2)
        self.assertEqual(len(payload["records"]), 1)

        record = LabelPrintRecord.objects.get()
        self.assertEqual(record.component, self.component)
        self.assertEqual(record.copies, 2)
        self.assertEqual(record.status, LabelPrintRecord.Status.SUCCESS)
        self.assertEqual(str(record.component_uid), str(self.component.uid))

    def test_label_print_requires_components(self):
        response = self.json_request(
            "post", "api:label_print", {}, token=self.user_token,
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "no_components")

    def test_label_history_permissions(self):
        LabelPrintRecord.objects.create(
            component=self.component, component_name=self.component.name,
            component_model=self.component.model_number,
            component_uid=self.component.uid, copies=1,
            operator=self.superuser, status=LabelPrintRecord.Status.SUCCESS,
        )
        LabelPrintRecord.objects.create(
            component=self.component, component_name=self.component.name,
            component_model=self.component.model_number,
            component_uid=self.component.uid, copies=1,
            operator=self.user, status=LabelPrintRecord.Status.SUCCESS,
        )

        normal = self.json_request(
            "get", "api:label_history", token=self.user_token,
        ).json()
        self.assertEqual(normal["count"], 1)

        admin = self.json_request(
            "get", "api:label_history", token=self.super_token,
        ).json()
        self.assertEqual(admin["count"], 2)

    def test_label_preview(self):
        template = LabelTemplate.objects.create(
            name="预览模板", width_mm=40, height_mm=30, is_default=True,
        )
        response = self.json_request(
            "get", "api:label_preview", token=self.user_token,
            args=[self.component.pk], query={"template": template.pk},
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["template"]["id"], template.pk)
        self.assertTrue(payload["layout"]["lines"])

    def test_export_components_xlsx(self):
        response = self.client.get(
            reverse("api:label_export_components"),
            headers=self.auth_headers(self.user_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn("filename*=UTF-8''", response["Content-Disposition"])

    def test_export_history_xlsx(self):
        response = self.client.get(
            reverse("api:label_export_history"),
            headers=self.auth_headers(self.user_token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(
            "spreadsheetml", response["Content-Type"],
        )

    def test_export_components_only_selected(self):
        response = self.client.get(
            reverse("api:label_export_components"),
            {"ids": str(self.other_component.pk)},
            headers=self.auth_headers(self.user_token),
        )
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(io.BytesIO(response.content)).active
        rows = list(sheet.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], self.other_component.name)

    def test_export_requires_auth(self):
        response = self.client.get(reverse("api:label_export_components"))
        self.assertEqual(response.status_code, 401)


class BomApiTests(ApiTestBase):
    def setUp(self):
        self.token = self.obtain_token()

    def import_bom(self):
        upload = build_bom_file([
            ["贴片电阻", "RC0603-10K", "Yageo", 60, "R1", ""],
        ])
        return self.client.post(
            reverse("api:bom_import"),
            {"name": "API BOM", "file": upload},
            headers=self.auth_headers(self.token),
        )

    def test_import_bom(self):
        response = self.import_bom()
        self.assertEqual(response.status_code, 201)
        payload = response.json()

        self.assertEqual(payload["result"]["matched"], 1)
        self.assertEqual(payload["bom"]["name"], "API BOM")
        self.assertEqual(payload["bom"]["summary"]["shortage_components"], 1)
        self.assertEqual(payload["bom"]["items"][0]["shortage"], 10)
        self.assertEqual(payload["bom"]["items"][0]["suggested_purchase"], 30)

        bom = Bom.objects.get(name="API BOM")
        self.assertEqual(bom.items.get().component, self.component)

    def test_list_and_detail(self):
        bom_id = self.import_bom().json()["bom"]["id"]

        response = self.client.get(
            reverse("api:bom_list"), headers=self.auth_headers(self.token),
        )
        self.assertEqual(response.json()["count"], 1)

        response = self.client.get(
            reverse("api:bom_detail", args=[bom_id]),
            headers=self.auth_headers(self.token),
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["summary"]["component_count"], 1)

    def test_import_template(self):
        response = self.client.get(
            reverse("api:bom_import_template"),
            headers=self.auth_headers(self.token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])

    def test_delete_bom(self):
        bom_id = self.import_bom().json()["bom"]["id"]
        response = self.client.post(
            reverse("api:bom_delete", args=[bom_id]),
            headers=self.auth_headers(self.token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Bom.objects.filter(pk=bom_id).exists())

    def test_xml_preview_and_import(self):
        xml = """<Bom><元件>
          <元件名称>贴片电阻</元件名称>
          <型号>RC0603-10K</型号>
          <制造商>Yageo</制造商>
          <数量>10</数量>
          <位号>R1</位号>
        </元件></Bom>"""
        preview = self.client.post(
            reverse("api:bom_import_xml_preview"),
            {"file": build_xml_file(xml)},
            headers=self.auth_headers(self.token),
        )
        info = preview.json()
        self.assertEqual(preview.status_code, 200)
        self.assertEqual(info["suggested_row_tag"], "元件")
        self.assertEqual(info["suggested_mapping"]["model_number"], "型号")

        response = self.client.post(
            reverse("api:bom_import_xml"),
            {
                "name": "XML API BOM",
                "row_tag": info["suggested_row_tag"],
                "mapping": json.dumps(info["suggested_mapping"]),
                "file": build_xml_file(xml),
            },
            headers=self.auth_headers(self.token),
        )
        payload = response.json()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(payload["bom"]["source_format"], "xml")
        self.assertEqual(payload["bom"]["items"][0]["required_quantity"], 10)


class AiApiTests(ApiTestBase):
    def setUp(self):
        self.token = self.obtain_token()

    def test_ai_chat_success(self):
        with patch("api.ai_views.chat", return_value={
            "answer": "建议补货 10 个", "model": "test-model", "usage": None,
        }):
            response = self.client.post(
                reverse("api:ai_chat"),
                data=json.dumps({"message": "分析低库存"}),
                content_type="application/json",
                headers=self.auth_headers(self.token),
            )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["answer"], "建议补货 10 个")

    def test_ai_chat_requires_message(self):
        response = self.client.post(
            reverse("api:ai_chat"),
            data=json.dumps({}),
            content_type="application/json",
            headers=self.auth_headers(self.token),
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["code"], "no_message")

    def test_ai_chat_not_configured(self):
        with patch(
            "api.ai_views.chat",
            side_effect=AIConfigError("未配置 AI API。"),
        ):
            response = self.client.post(
                reverse("api:ai_chat"),
                data=json.dumps({"message": "分析"}),
                content_type="application/json",
                headers=self.auth_headers(self.token),
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "ai_not_configured")

    def test_ai_chat_requires_auth(self):
        response = self.client.post(
            reverse("api:ai_chat"),
            data=json.dumps({"message": "分析"}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 401)

    def test_ai_config_get_default(self):
        response = self.client.get(
            reverse("api:ai_config"),
            headers=self.auth_headers(self.token),
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload["configured"])
        self.assertFalse(payload["has_key"])

    def test_ai_config_update_and_mask_key(self):
        response = self.client.post(
            reverse("api:ai_config"),
            data=json.dumps({
                "api_base_url": "https://api.example.test/v1",
                "api_key": "secret-key",
                "model": "user-model",
            }),
            content_type="application/json",
            headers=self.auth_headers(self.token),
        )
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["configured"])
        self.assertTrue(payload["has_key"])
        self.assertNotIn("api_key", payload)

        config = self.user.ai_config
        self.assertEqual(config.api_key, "secret-key")
        self.assertEqual(config.model, "user-model")

    def test_ai_config_clear_key(self):
        self.client.post(
            reverse("api:ai_config"),
            data=json.dumps({
                "api_base_url": "https://api.example.test/v1",
                "api_key": "secret-key",
                "model": "user-model",
            }),
            content_type="application/json",
            headers=self.auth_headers(self.token),
        )
        response = self.client.post(
            reverse("api:ai_config"),
            data=json.dumps({"clear_key": True}),
            content_type="application/json",
            headers=self.auth_headers(self.token),
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["has_key"])
