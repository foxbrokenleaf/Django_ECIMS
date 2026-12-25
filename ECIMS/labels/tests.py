"""labels 应用测试：标签导出页面、导出列表与 Excel 导出。"""

import uuid
from datetime import datetime
from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from accounts.roles import Role, set_role
from components.models import Category, Component

from .exports import COMPONENT_EXPORT_COLUMNS, XLSX_CONTENT_TYPE

User = get_user_model()


def create_warehouse_user(username):
    user = User.objects.create_user(username=username, password="pw12345678")
    set_role(user, Role.WAREHOUSE)
    return user


class LabelExportPageTests(TestCase):
    """标签导出主页：登录、筛选与扫码查询。"""

    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="电阻", code="RES")
        cls.component = Component.objects.create(
            name="贴片电阻", model_number="RC0603-10K", category=cls.category,
            value="10kΩ", package="0603", stock_quantity=100, safety_stock=20, unit="个",
        )
        cls.other_component = Component.objects.create(
            name="别人的元件", model_number="OTHER-1", category=cls.category,
            stock_quantity=5, safety_stock=20,
        )

    def setUp(self):
        self.user = create_warehouse_user("tester")
        self.client.force_login(self.user)

    def test_home_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("labels:home"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_normal_user_cannot_export_labels(self):
        normal = User.objects.create_user("label-normal", password="pw12345678")
        self.client.force_login(normal)
        self.assertEqual(self.client.get(reverse("labels:home")).status_code, 403)

    def test_home_is_export_page_not_print_page(self):
        response = self.client.get(reverse("labels:home"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "标签导出")
        self.assertContains(response, "导出 Excel")
        self.assertNotContains(response, "打印标签")
        self.assertNotContains(response, "打印记录")
        self.assertNotContains(response, "标签模板")

    def test_home_keyword_filter(self):
        response = self.client.get(reverse("labels:home"), {"q": "RC0603"})
        self.assertContains(response, "贴片电阻")
        self.assertNotContains(response, "别人的元件")

    def test_home_search_by_uid(self):
        response = self.client.get(
            reverse("labels:home"), {"q": str(self.component.uid)}
        )
        self.assertContains(response, "贴片电阻")
        self.assertNotContains(response, "别人的元件")

    def test_home_search_multiple_terms_uses_and(self):
        response = self.client.get(reverse("labels:home"), {"q": "贴片 0603"})
        self.assertContains(response, "贴片电阻")
        self.assertNotContains(response, "别人的元件")

        response = self.client.get(reverse("labels:home"), {"q": "贴片 OTHER"})
        self.assertContains(response, "没有符合条件的元件")

    def test_home_filters_by_category_path(self):
        leaf = Category.objects.create(name="贴片电阻", parent=self.category)
        self.component.category = leaf
        self.component.save(update_fields=["category"])

        response = self.client.get(
            reverse("labels:home"), {"category_path": "电阻/贴片电阻"},
        )
        self.assertContains(response, "贴片电阻")
        self.assertNotContains(response, "别人的元件")
        self.assertContains(
            response, f'id="filterCategoryId" value="{leaf.pk}"',
        )

    def test_home_filters_combine_with_and(self):
        leaf = Category.objects.create(name="贴片电阻", parent=self.category)
        self.component.category = leaf
        self.component.save(update_fields=["category"])

        response = self.client.get(
            reverse("labels:home"),
            {
                "q": "贴片",
                "category_path": "电阻/贴片电阻",
                "has_stock": "1",
            },
        )
        self.assertContains(response, "贴片电阻")
        self.assertNotContains(response, "别人的元件")

    def test_home_low_stock_filter(self):
        response = self.client.get(reverse("labels:home"), {"low_stock": "1"})
        self.assertContains(response, "别人的元件")
        self.assertNotContains(response, "贴片电阻")

    def test_scan_by_uid(self):
        response = self.client.get(reverse("labels:scan", args=[self.component.uid]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "贴片电阻")

    def test_scan_unknown_uid_returns_404(self):
        response = self.client.get(reverse("labels:scan", args=[uuid.uuid4()]))
        self.assertEqual(response.status_code, 404)


class LabelListTests(TestCase):
    """导出列表：加入、移除、清空与导出。"""

    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="电阻")
        cls.component = Component.objects.create(
            name="贴片电阻", model_number="LIST-R-1", category=cls.category,
            stock_quantity=10, safety_stock=2,
        )
        cls.other = Component.objects.create(
            name="贴片电容", model_number="LIST-C-1", category=cls.category,
            stock_quantity=20, safety_stock=2,
        )

    def setUp(self):
        self.user = create_warehouse_user("list-user")
        self.client.force_login(self.user)

    def test_home_shows_list_entry_and_add_button(self):
        response = self.client.get(reverse("labels:home"))
        self.assertContains(response, reverse("labels:list"))
        self.assertContains(response, "加入所选到列表")
        self.assertContains(response, reverse("labels:list_add"))

    def test_add_single_component_to_list(self):
        response = self.client.post(
            reverse("labels:list_add"),
            {"add_component": self.component.pk},
        )
        self.assertRedirects(response, reverse("labels:home"))
        self.assertEqual(
            self.client.session["label_component_list"],
            [self.component.pk],
        )

        page = self.client.get(reverse("labels:list"))
        self.assertContains(page, "贴片电阻")
        self.assertContains(page, "导出列表 Excel")
        self.assertNotContains(page, "打印")

    def test_bulk_add_and_deduplicate(self):
        self.client.post(
            reverse("labels:list_add"),
            {"component": [self.component.pk, self.other.pk, self.component.pk]},
        )
        self.assertEqual(
            self.client.session["label_component_list"],
            [self.component.pk, self.other.pk],
        )

        self.client.post(
            reverse("labels:list_add"),
            {"component": [self.component.pk]},
        )
        self.assertEqual(
            self.client.session["label_component_list"],
            [self.component.pk, self.other.pk],
        )

    def test_remove_and_clear_list(self):
        self.client.post(
            reverse("labels:list_add"),
            {"component": [self.component.pk, self.other.pk]},
        )
        self.client.post(
            reverse("labels:list_remove"),
            {"remove_component": self.component.pk},
        )
        self.assertEqual(
            self.client.session["label_component_list"],
            [self.other.pk],
        )

        self.client.post(reverse("labels:list_clear"))
        self.assertEqual(self.client.session.get("label_component_list", []), [])

    def test_export_list_components(self):
        self.client.post(
            reverse("labels:list_add"),
            {"component": [self.component.pk]},
        )
        response = self.client.post(
            reverse("labels:export_components"),
            {
                "export_selected": "1",
                "component": [self.component.pk],
            },
        )
        self.assertEqual(response.status_code, 200)
        sheet = load_workbook(BytesIO(response.content)).active
        rows = list(sheet.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "贴片电阻")


class LabelExportTests(TestCase):
    """Excel 导出：登录校验、筛选条件与文件格式。"""

    @classmethod
    def setUpTestData(cls):
        cls.category = Category.objects.create(name="电阻", code="RES-EXP")
        cls.component = Component.objects.create(
            name="贴片电阻", model_number="RC0603-10K-EXP", category=cls.category,
            value="10kΩ", package="0603", stock_quantity=100, safety_stock=20,
            unit="个", storage_location="A柜-1层", batch_number="B202401",
        )
        cls.other_component = Component.objects.create(
            name="别人的元件", model_number="OTHER-EXP-1", category=cls.category,
            stock_quantity=5, safety_stock=20,
        )

    def setUp(self):
        self.user = create_warehouse_user("exporter")
        self.client.force_login(self.user)

    @staticmethod
    def load_sheet(response):
        return load_workbook(BytesIO(response.content)).active

    def test_component_export_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("labels:export_components"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_component_export_returns_filtered_workbook(self):
        response = self.client.get(
            reverse("labels:export_components"), {"q": "RC0603-10K-EXP"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], XLSX_CONTENT_TYPE)
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertIn("filename*=UTF-8''", response["Content-Disposition"])

        sheet = self.load_sheet(response)
        self.assertEqual(sheet.title, "元件标签清单")
        headers = [cell.value for cell in sheet[1]]
        self.assertEqual(headers[0], "序号")
        self.assertIn("元件名称", headers)
        self.assertIn("元件UID", headers)
        self.assertIn("末端品类名", headers)
        self.assertIn("描述", headers)
        self.assertEqual(sheet.freeze_panes, "A2")
        self.assertIsNotNone(sheet.auto_filter.ref)

        rows = list(sheet.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "贴片电阻")
        self.assertEqual(rows[0][2], "RC0603-10K-EXP")
        self.assertEqual(rows[0][headers.index("末端品类名")], "电阻")
        self.assertEqual(rows[0][headers.index("库存预警")], "否")

    def test_component_export_has_leaf_category_and_description(self):
        parent = Category.objects.create(name="无源元件")
        middle = Category.objects.create(name="二极管", parent=parent)
        leaf = Category.objects.create(name="发光二极管", parent=middle)
        component = Component.objects.create(
            name="发光二极管", model_number="LED-EXP-1", category=leaf,
            description="红色 0603", stock_quantity=1, safety_stock=1,
        )

        response = self.client.get(
            reverse("labels:export_components"), {"q": "LED-EXP-1"},
        )
        sheet = self.load_sheet(response)
        headers = [cell.value for cell in sheet[1]]
        row = list(sheet.iter_rows(min_row=2, values_only=True))[0]

        self.assertEqual(
            row[headers.index("品类")], "无源元件/二极管/发光二极管",
        )
        self.assertEqual(row[headers.index("末端品类名")], "发光二极管")
        self.assertEqual(row[headers.index("描述")], "红色 0603")
        self.assertEqual(row[headers.index("元件名称")], component.name)

    def test_component_export_honours_low_stock_filter(self):
        response = self.client.get(
            reverse("labels:export_components"), {"low_stock": "1"},
        )
        sheet = self.load_sheet(response)
        headers = [cell.value for cell in sheet[1]]
        rows = list(sheet.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "别人的元件")
        self.assertEqual(rows[0][headers.index("库存预警")], "是")

    def test_component_export_filters_by_updated_date(self):
        today = datetime.now().date().isoformat()
        response = self.client.get(
            reverse("labels:export_components"),
            {"q": "RC0603-10K-EXP", "updated_from": today, "updated_to": today},
        )
        rows = list(self.load_sheet(response).iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "贴片电阻")

        response = self.client.get(
            reverse("labels:export_components"),
            {"q": "RC0603-10K-EXP", "updated_from": "2099-01-01"},
        )
        rows = list(self.load_sheet(response).iter_rows(min_row=2, values_only=True))
        self.assertEqual(rows, [])

    def test_component_export_selected_components(self):
        response = self.client.post(
            reverse("labels:export_components"),
            {
                "export_selected": "1",
                "component": [self.other_component.pk],
            },
        )
        self.assertEqual(response.status_code, 200)
        rows = list(self.load_sheet(response).iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][1], "别人的元件")

    def test_component_export_selected_requires_selection(self):
        response = self.client.post(
            reverse("labels:export_components"),
            {"export_selected": "1"},
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "请先勾选需要导出的元件")

    def test_component_export_supports_dual_layout(self):
        """双联导出：表头带 _1/_2 后缀，两条元件并排写入同一行。"""
        response = self.client.get(
            reverse("labels:export_components"), {"layout": "dual"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], XLSX_CONTENT_TYPE)

        sheet = self.load_sheet(response)
        self.assertEqual(sheet.title, "元件标签清单-双联")

        column_count = len(COMPONENT_EXPORT_COLUMNS)
        headers = [cell.value for cell in sheet[1]]
        self.assertEqual(len(headers), column_count * 2)
        self.assertEqual(headers[0], "序号_1")
        self.assertEqual(headers[1], "元件名称_1")
        self.assertEqual(headers[column_count], "序号_2")
        self.assertEqual(headers[column_count + 1], "元件名称_2")
        self.assertEqual(sheet.freeze_panes, "A2")
        self.assertIsNotNone(sheet.auto_filter.ref)

        rows = list(sheet.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], 1)
        self.assertEqual(rows[0][column_count], 2)
        self.assertEqual(
            {rows[0][1], rows[0][column_count + 1]},
            {"贴片电阻", "别人的元件"},
        )

    def test_component_export_dual_layout_pads_odd_row(self):
        """元件数为奇数时，最后一行右联留空。"""
        response = self.client.get(
            reverse("labels:export_components"),
            {"q": "RC0603-10K-EXP", "layout": "dual"},
        )
        sheet = self.load_sheet(response)
        column_count = len(COMPONENT_EXPORT_COLUMNS)
        rows = list(sheet.iter_rows(min_row=2, values_only=True))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][0], 1)
        self.assertEqual(rows[0][1], "贴片电阻")
        self.assertTrue(all(value is None for value in rows[0][column_count:]))

    def test_pages_show_export_buttons(self):
        home = self.client.get(reverse("labels:home"), {"q": "RC0603"})
        self.assertContains(home, "导出 Excel")
        self.assertContains(home, "导出双联表格")
        self.assertContains(home, "导出所选")
        self.assertContains(home, 'name="updated_from"')
        self.assertContains(home, 'name="updated_to"')
        self.assertContains(home, reverse("labels:export_components"))
        self.assertContains(home, "?q=RC0603")
        self.assertContains(home, "layout=dual")

        self.client.post(
            reverse("labels:list_add"), {"component": [self.component.pk]},
        )
        listed = self.client.get(reverse("labels:list"))
        self.assertContains(listed, "导出列表 Excel")
        self.assertContains(listed, reverse("labels:export_components"))
