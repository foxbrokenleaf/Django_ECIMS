"""BOM 导入与缺口分析测试。"""

import io

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from openpyxl import Workbook

from accounts.roles import Role, set_role
from components.models import Category, Component

from .importers import BOM_HEADERS
from .models import Bom


def create_warehouse_user(username):
    user = get_user_model().objects.create_user(
        username=username, password="test-pass-123",
    )
    set_role(user, Role.WAREHOUSE)
    return user


def build_xml_file(content, filename="lcsc-bom.xml"):
    return SimpleUploadedFile(
        filename, content.encode("utf-8"), content_type="application/xml",
    )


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


class BomViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_warehouse_user("bom-user")
        cls.other = get_user_model().objects.create_user(
            username="bom-other", password="test-pass-123",
        )
        cls.category = Category.objects.create(name="电阻")
        cls.component = Component.objects.create(
            name="贴片电阻 10kΩ", model_number="RC0603-10K",
            manufacturer="Yageo", category=cls.category,
            stock_quantity=5, safety_stock=2, unit="个",
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_import_creates_bom_and_analysis(self):
        upload = build_bom_file([
            ["贴片电阻", "RC0603-10K", "Yageo", 10, "R1,R2", ""],
            ["未知电阻", "UNKNOWN-1", "", 2, "R3", ""],
        ])
        response = self.client.post(
            reverse("boms:bom_import"),
            {"name": "测试 BOM", "file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "导入结果")

        bom = Bom.objects.get(name="测试 BOM")
        self.assertEqual(bom.items.count(), 2)
        self.assertEqual(bom.items.filter(component=self.component).count(), 1)
        self.assertEqual(bom.items.filter(component__isnull=True).count(), 1)

        detail = self.client.get(reverse("boms:bom_detail", args=[bom.pk]))
        self.assertContains(detail, "缺口分析")
        self.assertContains(detail, "缺货")
        self.assertContains(detail, "未匹配")

    def test_import_requires_file(self):
        response = self.client.post(reverse("boms:bom_import"), {})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "请选择要导入")

    def test_template_download(self):
        response = self.client.get(reverse("boms:bom_import_template"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn("filename*=UTF-8''", response["Content-Disposition"])

    def test_delete_bom_permissions(self):
        bom = Bom.objects.create(name="待删 BOM", created_by=self.user)

        self.client.force_login(self.other)
        response = self.client.post(reverse("boms:bom_delete", args=[bom.pk]))
        self.assertEqual(response.status_code, 403)

        self.client.force_login(self.user)
        response = self.client.post(reverse("boms:bom_delete", args=[bom.pk]))
        self.assertRedirects(response, reverse("boms:bom_list"))
        self.assertFalse(Bom.objects.filter(pk=bom.pk).exists())

    def test_xml_import_with_custom_mapping(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <Bom>
          <元件>
            <元件名称>贴片电阻 10kΩ</元件名称>
            <型号>RC0603-10K</型号>
            <制造商>Yageo</制造商>
            <数量>10</数量>
            <位号>R1</位号>
          </元件>
        </Bom>
        """
        upload = build_xml_file(xml)
        response = self.client.post(
            reverse("boms:bom_import"),
            {"name": "XML BOM", "file": upload},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "配置 XML 字段映射")
        self.assertFalse(Bom.objects.filter(name="XML BOM").exists())

        response = self.client.post(
            reverse("boms:bom_import_xml"),
            {
                "row_tag": "元件",
                "map_name": "元件名称",
                "map_model_number": "型号",
                "map_manufacturer": "制造商",
                "map_quantity": "数量",
                "map_reference": "位号",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "导入结果")

        bom = Bom.objects.get(name="XML BOM")
        self.assertEqual(bom.source_format, "xml")
        self.assertEqual(bom.mapping["model_number"], "型号")
        item = bom.items.get()
        self.assertEqual(item.component, self.component)
        self.assertEqual(item.quantity, 10)

    def test_xml_import_requires_model_and_quantity_mapping(self):
        xml = "<Bom><元件><型号>RC0603-10K</型号><数量>1</数量></元件></Bom>"
        self.client.post(
            reverse("boms:bom_import"),
            {"name": "缺映射", "file": build_xml_file(xml)},
        )
        response = self.client.post(
            reverse("boms:bom_import_xml"),
            {"row_tag": "元件", "map_name": "元件名称"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "请配置「型号/料号」")
        self.assertFalse(Bom.objects.filter(name="缺映射").exists())
