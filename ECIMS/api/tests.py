"""移动端 API 测试：认证、元件查询、品类、库存流水与出入库。"""

import json
import uuid
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from components.models import Category, Component, StockRecord

from .models import ApiToken

User = get_user_model()


class ApiTestBase(TestCase):
    """公共测试数据与登录辅助。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(
            username="api-user", password="test-pass-123",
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

    def obtain_token(self):
        response = self.login()
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["token"]

    def auth_headers(self, token):
        return {"Authorization": f"Bearer {token}"}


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
