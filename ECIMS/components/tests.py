"""components 应用测试：Jinja2 模板助手 + 品类/元件管理视图。"""

import io
import uuid
from datetime import datetime
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.conf import settings
from django.http import QueryDict
from django.templatetags.static import static
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from openpyxl import Workbook

from accounts.roles import Role, set_role

from . import jinja2_env
from .forms import ComponentForm
from .importers import IMPORT_HEADERS
from .models import Category, Component, StockRecord


def create_warehouse_user(username, password="test-pass-123", **extra):
    user = get_user_model().objects.create_user(
        username=username, password=password, **extra,
    )
    set_role(user, Role.WAREHOUSE)
    return user


def build_import_file(rows, headers=None, filename="components.xlsx"):
    """构造一个用于批量导入测试的 xlsx 文件。"""
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(list(headers or IMPORT_HEADERS))
    for row in rows:
        sheet.append(list(row))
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
    """一行合法的元件导入数据（按 IMPORT_HEADERS 顺序）。"""
    values = {
        "name": "导入电阻", "model_number": "IMP-1", "category": "电阻",
        "code": "", "manufacturer": "Yageo", "package": "0603",
        "mount_type": "贴片", "value": "1kΩ", "tolerance": "1%",
        "voltage": "50V", "power": "0.1W", "unit": "个",
        "safety_stock": 5, "initial_stock": 10, "location": "A柜",
        "batch": "B1", "price": "0.0100", "supplier": "立创商城",
        "description": "导入测试", "extra_specs": '{"温度系数": "±100ppm"}',
        "uid": "",
    }
    values.update(overrides)
    return [
        values["name"], values["model_number"], values["category"],
        values["code"], values["manufacturer"], values["package"],
        values["mount_type"], values["value"], values["tolerance"],
        values["voltage"], values["power"], values["unit"],
        values["safety_stock"], values["initial_stock"], values["location"],
        values["batch"], values["price"], values["supplier"],
        values["description"], values["extra_specs"], values["uid"],
    ]


def render_template(source, **context):
    """用 components 的 Jinja2 环境渲染一段模板片段，返回渲染结果。"""
    env = jinja2_env.environment(autoescape=True)
    return env.from_string(source).render(**context)


def count_action(html, title):
    """统计带指定 title 的操作按钮数，用于断言列表渲染出的行数。"""
    return html.count(f'title="{title}"')


class StaticSettingsTests(SimpleTestCase):
    """后台静态资源路径与 DEBUG=False 时的静态文件服务。"""

    def test_static_url_is_absolute(self):
        self.assertTrue(settings.STATIC_URL.startswith("/"))
        self.assertTrue(static("admin/css/base.css").startswith("/static/"))

    def test_admin_css_is_served(self):
        response = self.client.get("/static/admin/css/base.css")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/css", response["Content-Type"])


class QuerystringFunctionTests(SimpleTestCase):
    """querystring() 保留 / 覆盖 / 移除 URL 参数。"""

    def setUp(self):
        self.request = SimpleNamespace(GET=QueryDict("q=电阻&page=2"))

    def test_keeps_existing_params(self):
        params = QueryDict(render_template("{{ querystring(page=3) }}", request=self.request))
        self.assertEqual(params["q"], "电阻")
        self.assertEqual(params["page"], "3")

    def test_empty_value_removes_param(self):
        params = QueryDict(render_template("{{ querystring(page='') }}", request=self.request))
        self.assertEqual(params["q"], "电阻")
        self.assertNotIn("page", params)

    def test_works_without_request(self):
        self.assertEqual(render_template("{{ querystring(page=1) }}"), "page=1")


class NavActiveFunctionTests(SimpleTestCase):
    """nav_active() 导航高亮，支持视图名前缀匹配。"""

    def _render(self, view_name, *names):
        request = SimpleNamespace(resolver_match=SimpleNamespace(view_name=view_name))
        source = "{{ nav_active(" + ", ".join(f"'{n}'" for n in names) + ") }}"
        return render_template(source, request=request)

    def test_prefix_match_detail_page(self):
        self.assertEqual(self._render("components:category_detail", "components:category"), "active")

    def test_exact_match(self):
        self.assertEqual(self._render("components:category_list", "components:category_list"), "active")

    def test_no_match_returns_empty(self):
        self.assertEqual(self._render("components:component_list", "components:category"), "")

    def test_missing_resolver_match(self):
        self.assertEqual(render_template("{{ nav_active('components:category') }}"), "")


class StockBadgeFunctionTests(SimpleTestCase):
    """stock_badge() 库存徽章渲染。模型实例无需入库。"""

    def test_low_stock_shows_danger_badge(self):
        component = Component(
            name="贴片电阻", model_number="RC0603-10K",
            stock_quantity=5, safety_stock=20,
        )
        html = render_template("{{ stock_badge(component) }}", component=component)
        self.assertIn("bg-danger-subtle", html)
        self.assertIn("5 个", html)
        self.assertIn('title="安全库存 20"', html)

    def test_normal_stock_shows_success_badge(self):
        component = Component(
            name="贴片电阻", model_number="RC0603-10K",
            stock_quantity=100, safety_stock=20,
        )
        html = render_template("{{ stock_badge(component) }}", component=component)
        self.assertIn("bg-success-subtle", html)
        self.assertIn("100 个", html)

    def test_without_unit(self):
        component = Component(
            name="贴片电阻", model_number="RC0603-10K",
            stock_quantity=5, safety_stock=20,
        )
        html = render_template("{{ stock_badge(component, False) }}", component=component)
        self.assertIn("5</span>", html)


class RecordTypeBadgeFunctionTests(SimpleTestCase):
    """record_type_badge() 出入库类型徽章。"""

    def test_in_badge(self):
        html = render_template("{{ record_type_badge(record) }}", record=StockRecord(record_type="IN"))
        self.assertIn("bg-success-subtle", html)
        self.assertIn("入库", html)

    def test_out_badge(self):
        html = render_template("{{ record_type_badge(record) }}", record=StockRecord(record_type="OUT"))
        self.assertIn("bg-danger-subtle", html)
        self.assertIn("出库", html)

    def test_adjust_badge(self):
        html = render_template("{{ record_type_badge(record) }}", record=StockRecord(record_type="ADJUST"))
        self.assertIn("bg-warning-subtle", html)
        self.assertIn("盘点调整", html)

    def test_unknown_type_falls_back(self):
        html = render_template("{{ record_type_badge(record) }}", record=StockRecord(record_type="XX"))
        self.assertIn("bg-secondary-subtle", html)


class ComponentUidTests(TestCase):
    """元件唯一标识符：新增可手填、留空自动生成、创建后不可修改。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser(
            username="uid-root", email="uid@example.com", password="test-pass-123"
        )
        cls.category = Category.objects.create(name="电阻", code="RES-UID")

    def form_data(self, **overrides):
        data = {
            "name": "贴片电阻",
            "model_number": "UID-FORM-1",
            "category": self.category.pk,
            "manufacturer": "",
            "description": "",
            "package": "0603",
            "mount_type": "SMD",
            "value": "10kΩ",
            "tolerance": "",
            "voltage_rating": "",
            "power_rating": "",
            "extra_specs": "{}",
            "safety_stock": 0,
            "unit": "个",
            "storage_location": "",
            "batch_number": "",
            "reference_price": "0.0000",
            "supplier": "",
            "is_active": "on",
        }
        data.update(overrides)
        return data

    def test_uid_generated_automatically_and_unique(self):
        first = Component.objects.create(
            name="贴片电阻", model_number="UID-1", category=self.category,
        )
        second = Component.objects.create(
            name="贴片电容", model_number="UID-2", category=self.category,
        )

        self.assertIsNotNone(first.uid)
        self.assertIsNotNone(second.uid)
        self.assertNotEqual(first.uid, second.uid)

    def test_create_form_exposes_uid_field(self):
        form = ComponentForm()
        self.assertIn("uid", form.fields)
        self.assertFalse(form.fields["uid"].disabled)
        self.assertFalse(form.fields["uid"].required)
        # 新增页保持空白，由用户决定填写还是留空自动生成
        self.assertFalse(form["uid"].value())

    def test_blank_uid_is_generated_on_save(self):
        form = ComponentForm(self.form_data(uid=""))
        self.assertTrue(form.is_valid(), form.errors)

        component = form.save()
        self.assertIsNotNone(component.uid)
        self.assertEqual(len(str(component.uid)), 36)

    def test_manual_uid_is_saved(self):
        manual_uid = "12345678-1234-5678-1234-567812345678"
        form = ComponentForm(self.form_data(uid=manual_uid))
        self.assertTrue(form.is_valid(), form.errors)

        component = form.save()
        component.refresh_from_db()
        self.assertEqual(str(component.uid), manual_uid)

    def test_duplicate_uid_is_rejected(self):
        existing = Component.objects.create(
            name="已有元件", model_number="UID-DUP-0", category=self.category,
        )
        form = ComponentForm(self.form_data(
            model_number="UID-DUP-1", uid=str(existing.uid),
        ))

        self.assertFalse(form.is_valid())
        self.assertIn("uid", form.errors)
        self.assertFalse(Component.objects.filter(model_number="UID-DUP-1").exists())

    def test_invalid_uid_is_rejected(self):
        form = ComponentForm(self.form_data(uid="not-a-uuid"))
        self.assertFalse(form.is_valid())
        self.assertIn("uid", form.errors)

    def test_uid_cannot_be_changed_when_editing(self):
        component = Component.objects.create(
            name="贴片电阻", model_number="UID-EDIT-0", category=self.category,
        )
        original_uid = component.uid

        form = ComponentForm(instance=component)
        self.assertTrue(form.fields["uid"].disabled)

        form = ComponentForm(
            self.form_data(model_number="UID-EDIT-0", uid=str(uuid.uuid4())),
            instance=component,
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

        component.refresh_from_db()
        self.assertEqual(component.uid, original_uid)

    def test_list_and_detail_show_uid(self):
        component = Component.objects.create(
            name="贴片电阻", model_number="UID-3", category=self.category,
        )
        self.client.force_login(self.user)

        response = self.client.get(reverse("components:component_list"))
        self.assertContains(response, str(component.uid))

        response = self.client.get(
            reverse("components:component_detail", args=[component.pk])
        )
        self.assertContains(response, "唯一标识符ID")
        self.assertContains(response, str(component.uid))


class CategoryListViewTests(TestCase):
    """品类列表：分页参数与搜索条件配合 querystring 标签。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = create_warehouse_user("tester")
        Category.objects.bulk_create([
            Category(name=f"品类{i:02d}", code=f"C{i:03d}")
            for i in range(25)
        ])

    def setUp(self):
        self.client.force_login(self.user)

    def test_first_page_paginated(self):
        response = self.client.get(reverse("components:category_list"))
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertIn('共 <strong class="text-dark">25</strong> 条', html)
        self.assertIn("1 / 2", html)
        self.assertEqual(count_action(html, "编辑"), 20)
        self.assertContains(response, 'name="page"')
        self.assertContains(response, "跳转")
        # 侧边栏由 nav_active('components:category') 高亮
        self.assertIn(b"nav-link active", response.content)

    def test_second_page_has_rest_and_keeps_query(self):
        response = self.client.get(reverse("components:category_list"), {"q": "品类"})
        self.assertEqual(count_action(response.content.decode(), "编辑"), 20)

        response = self.client.get(
            reverse("components:category_list"), {"q": "品类", "page": 2}
        )
        html = response.content.decode()
        self.assertEqual(count_action(html, "编辑"), 5)
        # 分页链接由 querystring() 生成，应同时保留 q 与 page，且未被 HTML 转义
        self.assertIn("&page=1", html)
        self.assertNotIn("&amp;page=1", html)
        self.assertIn("q=", html)

    def test_invalid_page_falls_back_to_last(self):
        response = self.client.get(reverse("components:category_list"), {"page": 999})
        self.assertIn("2 / 2", response.content.decode())

    def test_detail_page_renders_children_and_components(self):
        parent = Category.objects.create(name="电阻", code="RES-D")
        child = Category.objects.create(name="贴片电阻", code="RES-D-SMD", parent=parent)
        Component.objects.create(
            name="贴片电阻 1kΩ", model_number="RC-D-1K",
            category=child, stock_quantity=100, safety_stock=10,
        )
        response = self.client.get(
            reverse("components:category_detail", args=[parent.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "子品类")
        self.assertContains(response, "贴片电阻")

        # 元件挂在子品类下，子品类页应渲染该元件及库存徽章
        response = self.client.get(
            reverse("components:category_detail", args=[child.pk])
        )
        self.assertContains(response, "贴片电阻 1kΩ")
        self.assertContains(response, "bg-success-subtle")


class CategoryFormViewTests(TestCase):
    """品类新增 / 编辑 / 停用页面渲染（Jinja2 模板）。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="category-owner", password="test-pass-123"
        )
        cls.superuser = create_warehouse_user(
            "category-root", email="root@example.com",
        )
        cls.category = Category.objects.create(name="电阻", code="RES")

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_create_page_renders(self):
        response = self.client.get(reverse("components:category_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "新增品类")
        self.assertContains(response, 'name="parent"')
        self.assertNotContains(response, 'name="code"')
        self.assertContains(response, "自动生成")

    def test_create_page_prefills_parent_from_query(self):
        self.client.force_login(self.superuser)
        response = self.client.get(
            reverse("components:category_create"), {"parent": self.category.pk},
        )
        self.assertContains(
            response, f'id="id_parent" value="{self.category.pk}"',
        )
        self.assertContains(response, f'value="{self.category.name}"')

    def test_category_form_has_parent_autocomplete(self):
        self.client.force_login(self.superuser)
        response = self.client.get(
            reverse("components:category_edit", args=[self.category.pk]),
        )
        self.assertContains(response, "parentSuggestions")
        self.assertContains(response, "id_parent_path")
        self.assertContains(response, reverse("components:category_search"))
        self.assertContains(response, "品类信息")

    def test_edit_parent_by_path(self):
        new_parent = Category.objects.create(name="新上级")
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("components:category_edit", args=[self.category.pk]),
            {
                "name": self.category.name,
                "description": "",
                "parent": "",
                "parent_path": new_parent.full_path,
            },
        )
        self.assertRedirects(response, reverse("components:category_list"))
        self.category.refresh_from_db()
        self.assertEqual(self.category.parent, new_parent)

    def test_category_search_excludes_subtree(self):
        child = Category.objects.create(name="子品类", parent=self.category)
        self.client.force_login(self.superuser)
        response = self.client.get(
            reverse("components:category_search"),
            {"q": "电阻", "exclude": self.category.pk},
        )
        paths = [item["full_path"] for item in response.json()["results"]]
        self.assertNotIn("电阻", paths)
        self.assertNotIn("电阻/子品类", paths)

        response = self.client.get(
            reverse("components:category_search"), {"q": "子品类"},
        )
        paths = [item["full_path"] for item in response.json()["results"]]
        self.assertIn("电阻/子品类", paths)

    def test_create_category_generates_code(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("components:category_create"),
            {"name": "自动编码品类", "parent": ""},
        )
        self.assertEqual(response.status_code, 302)

        category = Category.objects.get(name="自动编码品类")
        self.assertTrue(category.code.startswith("CAT-"))
        self.assertEqual(len(category.code), 36)

    def test_category_codes_are_unique(self):
        first = Category.objects.create(name="自动编码 A")
        second = Category.objects.create(name="自动编码 B")
        self.assertNotEqual(first.code, second.code)

    def test_bulk_create_children(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("components:category_bulk_create"),
            {"parent": self.category.pk, "names": "0603\n0805\n1206"},
        )
        self.assertEqual(response.status_code, 200)

        children = Category.objects.filter(parent=self.category).order_by("name")
        self.assertEqual(children.count(), 3)
        for child in children:
            self.assertTrue(child.code.startswith("CAT-"))

    def test_bulk_create_skips_existing_children(self):
        Category.objects.create(name="0603", parent=self.category)
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("components:category_bulk_create"),
            {"parent": self.category.pk, "names": "0603\n0805"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            Category.objects.filter(parent=self.category).count(), 2,
        )
        self.assertContains(response, "已跳过")

    def test_bulk_create_requires_superuser(self):
        self.client.force_login(self.user)
        self.assertEqual(
            self.client.get(reverse("components:category_bulk_create")).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("components:category_bulk_create"),
                {"parent": self.category.pk, "names": "0603"},
            ).status_code,
            403,
        )

    def test_normal_user_cannot_open_create_page(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("components:category_create"))
        self.assertEqual(response.status_code, 403)

    def test_normal_user_cannot_create_category(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("components:category_create"), {"name": "电容", "code": "CAP"}
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Category.objects.filter(name="电容").exists())

    def test_create_entry_hidden_from_normal_user(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("components:category_list"))
        self.assertNotContains(response, "新增品类")
        self.assertNotContains(response, reverse("components:category_create"))

    def test_create_entry_visible_for_superuser(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("components:category_list"))
        self.assertContains(response, "新增品类")
        self.assertContains(response, reverse("components:category_create"))

    def test_edit_page_renders_and_excludes_self(self):
        parent = Category.objects.create(name="被动器件", code="PAS")
        self.category.parent = parent
        self.category.save(update_fields=["parent"])

        response = self.client.get(
            reverse("components:category_edit", args=[self.category.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "编辑品类")
        self.assertContains(response, f'value="{parent.pk}"')
        self.assertNotContains(response, f'value="{self.category.pk}"')

    def test_delete_confirm_page_renders(self):
        response = self.client.get(
            reverse("components:category_delete", args=[self.category.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "确认删除")
        self.assertContains(response, "此操作不可恢复")
        self.assertContains(response, "电阻")

    def test_delete_leaf_category_hard_deletes(self):
        leaf = Category.objects.create(name="待删除叶子", parent=self.category)
        response = self.client.post(
            reverse("components:category_delete", args=[leaf.pk]),
        )
        self.assertRedirects(response, reverse("components:category_list"))
        self.assertFalse(Category.objects.filter(pk=leaf.pk).exists())

    def test_delete_category_blocked_by_children(self):
        child = Category.objects.create(name="子品类", parent=self.category)
        response = self.client.post(
            reverse("components:category_delete", args=[self.category.pk]),
        )
        self.assertRedirects(
            response,
            reverse("components:category_detail", args=[self.category.pk]),
        )
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())
        self.assertTrue(Category.objects.filter(pk=child.pk).exists())

    def test_delete_category_blocked_by_components(self):
        Component.objects.create(
            name="阻止删除", model_number="BLOCK-DEL-1",
            category=self.category,
        )
        response = self.client.post(
            reverse("components:category_delete", args=[self.category.pk]),
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(Category.objects.filter(pk=self.category.pk).exists())


class CategoryTreeViewTests(TestCase):
    """品类树：嵌套展示与树内增删改入口。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="tree-user", password="test-pass-123",
        )
        cls.superuser = create_warehouse_user(
            "tree-root", email="tree@example.com",
        )
        cls.root = Category.objects.create(name="无源元件")
        cls.middle = Category.objects.create(name="二极管", parent=cls.root)
        cls.leaf = Category.objects.create(name="发光二极管", parent=cls.middle)

    def test_tree_requires_login(self):
        response = self.client.get(reverse("components:category_tree"))
        self.assertEqual(response.status_code, 302)

    def test_tree_renders_nested_categories(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("components:category_tree"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "品类树")
        self.assertContains(response, "无源元件")
        self.assertContains(response, "二极管")
        self.assertContains(response, "发光二极管")
        self.assertContains(response, "无源元件/二极管/发光二极管")
        self.assertContains(response, reverse("components:category_tree"))

    def test_tree_shows_crud_actions(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("components:category_tree"))
        self.assertContains(
            response,
            reverse("components:category_create") + f"?parent={self.root.pk}",
        )
        self.assertContains(
            response, reverse("components:category_edit", args=[self.leaf.pk]),
        )
        self.assertContains(
            response, reverse("components:category_delete", args=[self.leaf.pk]),
        )

    def test_normal_user_does_not_see_add_child_action(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("components:category_tree"))
        self.assertNotContains(
            response,
            reverse("components:category_create") + f"?parent={self.root.pk}",
        )
        self.assertNotContains(
            response, reverse("components:category_edit", args=[self.leaf.pk]),
        )
        self.assertNotContains(
            response, reverse("components:category_delete", args=[self.leaf.pk]),
        )

    def test_tree_has_collapse_and_expand_controls(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("components:category_tree"))
        self.assertContains(response, 'data-target="tree-children-')
        self.assertContains(response, "全部展开")
        self.assertContains(response, "全部收起")
        self.assertContains(response, "tree-toggle")

    def test_edit_rejects_parent_cycle(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("components:category_edit", args=[self.root.pk]),
            {"name": "无源元件", "parent": self.leaf.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "不能是自身或自己的子品类")
        self.root.refresh_from_db()
        self.assertIsNone(self.root.parent_id)


class DashboardViewTests(TestCase):
    """库存图表页：统计口径与页面渲染。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="chart-user", password="test-pass-123",
        )
        cls.category = Category.objects.create(name="电阻")
        Component.objects.create(
            name="贴片电阻", model_number="CHART-R-1",
            category=cls.category, stock_quantity=5, safety_stock=20,
        )
        Component.objects.create(
            name="贴片电容", model_number="CHART-C-1",
            category=cls.category, stock_quantity=10, safety_stock=2,
        )

    def test_dashboard_requires_login(self):
        response = self.client.get(reverse("components:dashboard"))
        self.assertEqual(response.status_code, 302)

    def test_dashboard_renders_statistics_and_charts(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("components:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "库存数据图表")
        self.assertContains(response, "元件总数")
        self.assertContains(response, "库存总量")
        self.assertContains(response, "低库存元件")
        self.assertContains(response, "categoryChart")
        self.assertContains(response, "statusChart")
        self.assertContains(response, "topStockChart")
        self.assertContains(response, 'id="chartData"')
        self.assertContains(response, "贴片电阻")


class ComponentViewTests(TestCase):
    """元件管理：列表筛选、增改删、出入库登记。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="engineer", password="test-pass-123"
        )
        cls.superuser = create_warehouse_user(
            "engineer-root", email="root@example.com",
        )
        cls.root = Category.objects.create(name="电阻", code="RES")
        cls.child = Category.objects.create(name="贴片电阻", code="RES-SMD", parent=cls.root)
        cls.other = Category.objects.create(name="电容", code="CAP")

        cls.resistor = Component.objects.create(
            name="贴片电阻 10kΩ", model_number="RC0603-10K", category=cls.child,
            manufacturer="Yageo", package="0603", value="10kΩ",
            stock_quantity=5, safety_stock=20,
        )
        cls.capacitor = Component.objects.create(
            name="贴片电容 100nF", model_number="CC0603-100N", category=cls.other,
            manufacturer="Samsung", package="0603", value="100nF",
            stock_quantity=500, safety_stock=100,
        )

    def setUp(self):
        self.client.force_login(self.superuser)

    def form_data(self, **overrides):
        data = {
            "name": "贴片电阻 4.7kΩ",
            "model_number": "RC0603-4K7",
            "category": self.child.pk,
            "manufacturer": "Yageo",
            "description": "常用分压电阻",
            "package": "0603",
            "mount_type": "SMD",
            "value": "4.7kΩ",
            "tolerance": "1%",
            "voltage_rating": "50V",
            "power_rating": "0.1W",
            "extra_specs": '{"温度系数": "±100ppm"}',
            "safety_stock": 20,
            "unit": "个",
            "storage_location": "A柜-3层-05格",
            "batch_number": "B2026",
            "reference_price": "0.0100",
            "supplier": "立创商城",
            "is_active": "on",
            "initial_stock": 30,
        }
        data.update(overrides)
        return data

    # ---- 列表与筛选 ----

    def test_list_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("components:component_list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_list_shows_components_with_stock_badge(self):
        response = self.client.get(reverse("components:component_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, '共 <strong class="text-dark">2</strong> 个元件')
        self.assertContains(response, "贴片电阻 10kΩ")
        # 低库存（5 <= 20）应渲染红色徽章
        self.assertContains(response, "bg-danger-subtle")
        self.assertContains(response, 'title="安全库存 20"')

    def test_list_grid_view_shows_image_name_and_package(self):
        response = self.client.get(
            reverse("components:component_list"), {"view": "grid"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "component-grid-card")
        self.assertContains(response, "贴片电阻 10kΩ")
        self.assertContains(response, "0603")
        self.assertContains(response, "component-grid-placeholder")

    def test_grid_toggle_keeps_filters(self):
        response = self.client.get(
            reverse("components:component_list"), {"q": "电阻"},
        )
        self.assertContains(response, "view=grid")
        self.assertContains(response, "q=%E7%94%B5%E9%98%BB")

    def test_list_search_matches_model_number(self):
        response = self.client.get(reverse("components:component_list"), {"q": "RC0603"})
        self.assertContains(response, "贴片电阻 10kΩ")
        self.assertNotContains(response, "贴片电容 100nF")

    def test_list_search_by_uid(self):
        response = self.client.get(
            reverse("components:component_list"), {"q": str(self.resistor.uid)}
        )
        self.assertContains(response, "贴片电阻 10kΩ")
        self.assertNotContains(response, "贴片电容 100nF")

    def test_list_search_by_uid_without_hyphens(self):
        keyword = str(self.resistor.uid).replace("-", "")
        response = self.client.get(
            reverse("components:component_list"), {"q": keyword}
        )
        self.assertContains(response, "贴片电阻 10kΩ")
        self.assertNotContains(response, "贴片电容 100nF")

    def test_list_search_by_unknown_uid_returns_empty(self):
        response = self.client.get(
            reverse("components:component_list"), {"q": str(uuid.uuid4())}
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "没有符合条件的元件")

    def test_list_filters_by_parent_category(self):
        response = self.client.get(
            reverse("components:component_list"), {"category": self.root.pk}
        )
        self.assertContains(response, "贴片电阻 10kΩ")
        self.assertNotContains(response, "贴片电容 100nF")
        self.assertContains(
            response, f'id="filterCategoryId" value="{self.root.pk}"',
        )

    def test_list_filters_by_category_path(self):
        response = self.client.get(
            reverse("components:component_list"),
            {"category_path": "电阻/贴片电阻"},
        )
        self.assertContains(response, "贴片电阻 10kΩ")
        self.assertNotContains(response, "贴片电容 100nF")
        self.assertContains(
            response, f'id="filterCategoryId" value="{self.child.pk}"',
        )

    def test_list_search_multiple_terms_uses_and(self):
        response = self.client.get(
            reverse("components:component_list"), {"q": "电阻 0603"},
        )
        self.assertContains(response, "贴片电阻 10kΩ")
        self.assertNotContains(response, "贴片电容 100nF")

        response = self.client.get(
            reverse("components:component_list"), {"q": "电阻 CC0603"},
        )
        self.assertContains(response, "没有符合条件的元件")

    def test_list_filters_combine_with_and(self):
        response = self.client.get(
            reverse("components:component_list"),
            {
                "q": "电阻",
                "category_path": "电阻/贴片电阻",
                "mount_type": "SMD",
                "low_stock": "1",
            },
        )
        self.assertContains(response, "贴片电阻 10kΩ")
        self.assertNotContains(response, "贴片电容 100nF")

    def test_inline_price_update(self):
        response = self.client.post(
            reverse("components:component_price", args=[self.resistor.pk]),
            {"price": "1.2345"},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["display"], "¥ 1.2345")
        self.resistor.refresh_from_db()
        self.assertEqual(str(self.resistor.reference_price), "1.2345")

    def test_inline_price_rejects_invalid_value(self):
        response = self.client.post(
            reverse("components:component_price", args=[self.resistor.pk]),
            {"price": "-1"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])

    def test_inline_price_requires_post_and_login(self):
        self.client.logout()
        response = self.client.post(
            reverse("components:component_price", args=[self.resistor.pk]),
            {"price": "1"},
        )
        self.assertEqual(response.status_code, 302)

    def test_list_filters_low_stock_only(self):
        response = self.client.get(reverse("components:component_list"), {"low_stock": "1"})
        html = response.content.decode()
        self.assertIn('共 <strong class="text-dark">1</strong> 个元件', html)
        self.assertIn('低库存 <strong class="text-danger">1</strong> 个', html)
        self.assertNotContains(response, "贴片电容 100nF")

    def test_list_filters_mount_type(self):
        response = self.client.get(
            reverse("components:component_list"), {"mount_type": "THT"}
        )
        html = response.content.decode()
        self.assertIn('共 <strong class="text-dark">0</strong> 个元件', html)
        self.assertIn("没有符合条件的元件", html)

    def test_list_paginates_and_keeps_filters(self):
        Component.objects.bulk_create([
            Component(
                name=f"批量元件{i:02d}", model_number=f"BULK-{i:03d}",
                category=self.child, manufacturer="Bulk",
            )
            for i in range(25)
        ])
        response = self.client.get(
            reverse("components:component_list"), {"q": "批量", "page": 2}
        )
        html = response.content.decode()
        self.assertIn('共 <strong class="text-dark">25</strong> 个元件', html)
        self.assertEqual(count_action(html, "查看"), 5)
        # 分页链接保留搜索条件且未被 HTML 转义
        self.assertContains(response, "q=")
        self.assertNotContains(response, "&amp;page=1")
        self.assertContains(response, "page=1")
        self.assertContains(response, 'name="page"')
        self.assertContains(response, "跳转")


    # ---- 新增 / 编辑 / 删除 ----

    def test_create_component_with_initial_stock(self):
        self.client.force_login(self.superuser)
        response = self.client.post(reverse("components:component_create"), self.form_data())
        component = Component.objects.get(model_number="RC0603-4K7")

        self.assertRedirects(
            response, reverse("components:component_detail", args=[component.pk])
        )
        self.assertEqual(component.created_by, self.superuser)
        self.assertEqual(component.stock_quantity, 30)
        self.assertEqual(component.extra_specs, {"温度系数": "±100ppm"})
        self.assertIsNotNone(component.uid)

        record = component.stock_records.get()
        self.assertEqual(record.record_type, StockRecord.RecordType.IN)
        self.assertEqual(record.quantity, 30)
        self.assertEqual(record.quantity_after, 30)
        self.assertEqual(record.operator, self.superuser)

    def test_category_search_returns_matching_full_paths(self):
        root = Category.objects.create(name="无源元件")
        middle = Category.objects.create(name="二极管", parent=root)
        leaf = Category.objects.create(name="发光二极管", parent=middle)

        self.client.force_login(self.user)
        response = self.client.get(
            reverse("components:category_search"), {"q": "二极管"},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["query"], "二极管")
        paths = [item["full_path"] for item in payload["results"]]
        self.assertIn("无源元件/二极管", paths)
        self.assertIn("无源元件/二极管/发光二极管", paths)
        self.assertIn(
            {
                "id": leaf.pk,
                "name": "发光二极管",
                "full_path": "无源元件/二极管/发光二极管",
            },
            payload["results"],
        )

    def test_create_component_auto_creates_category_path(self):
        self.client.force_login(self.superuser)
        data = self.form_data(
            model_number="AUTO-CAT-1",
            category="",
            category_path="无源元件/二极管/发光二极管",
        )
        response = self.client.post(reverse("components:component_create"), data)
        self.assertEqual(response.status_code, 302)

        component = Component.objects.get(model_number="AUTO-CAT-1")
        self.assertEqual(
            component.category.full_path,
            "无源元件/二极管/发光二极管",
        )
        self.assertEqual(
            Category.objects.filter(
                name__in=["无源元件", "二极管", "发光二极管"],
            ).count(),
            3,
        )
        self.assertEqual(
            Category.objects.get(name="发光二极管").parent.name, "二极管",
        )

    def test_create_duplicate_model_and_manufacturer_rejected(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("components:component_create"),
            self.form_data(model_number="RC0603-10K", manufacturer="Yageo"),
        )
        self.assertEqual(response.status_code, 200)
        # 表单 non_field_errors 由 component_form.html 渲染在 alert 中
        self.assertContains(response, "已存在")
        self.assertEqual(Component.objects.filter(model_number="RC0603-10K").count(), 1)

    def test_create_requires_name_and_model(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("components:component_create"), self.form_data(name="", model_number="")
        )
        self.assertEqual(response.status_code, 200)
        # 名称与型号两个必填错误，由 form_field 宏渲染为两条 text-danger
        html = response.content.decode()
        self.assertEqual(html.count('class="text-danger small mt-1"'), 2)
        self.assertEqual(Component.objects.count(), 2)

    def test_create_form_rejects_invalid_json_specs(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("components:component_create"),
            self.form_data(extra_specs="{not json}"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "请输入合法的 JSON")
        self.assertFalse(Component.objects.filter(model_number="RC0603-4K7").exists())

    def test_edit_component(self):
        response = self.client.post(
            reverse("components:component_edit", args=[self.resistor.pk]),
            self.form_data(name="贴片电阻 10kΩ 1%", model_number="RC0603-10K"),
        )
        self.assertRedirects(
            response, reverse("components:component_detail", args=[self.resistor.pk])
        )
        self.resistor.refresh_from_db()
        self.assertEqual(self.resistor.name, "贴片电阻 10kΩ 1%")
        self.assertEqual(self.resistor.storage_location, "A柜-3层-05格")

    def test_edit_page_hides_initial_stock_field(self):
        response = self.client.get(
            reverse("components:component_edit", args=[self.resistor.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="initial_stock"')
        self.assertContains(response, "当前库存")

    def test_delete_removes_from_database(self):
        response = self.client.post(
            reverse("components:component_delete", args=[self.resistor.pk])
        )
        self.assertRedirects(response, reverse("components:component_list"))
        self.assertFalse(Component.objects.filter(pk=self.resistor.pk).exists())
        self.assertNotContains(
            self.client.get(reverse("components:component_list")), "贴片电阻 10kΩ"
        )

    # ---- 出入库 ----

    def test_stock_in_updates_quantity(self):
        response = self.client.post(
            reverse("components:component_stock", args=[self.resistor.pk]),
            {"record_type": "IN", "quantity": 15, "unit_price": "0.0100",
             "batch_number": "B2026", "storage_location": "A柜", "remark": "补货"},
        )
        self.assertRedirects(
            response, reverse("components:component_detail", args=[self.resistor.pk])
        )
        self.resistor.refresh_from_db()
        self.assertEqual(self.resistor.stock_quantity, 20)

        record = self.resistor.stock_records.get()
        self.assertEqual(record.quantity, 15)
        self.assertEqual(record.quantity_after, 20)
        self.assertEqual(record.remark, "补货")

    def test_stock_out_stores_negative_quantity(self):
        self.client.post(
            reverse("components:component_stock", args=[self.resistor.pk]),
            {"record_type": "OUT", "quantity": 3},
        )
        self.resistor.refresh_from_db()
        self.assertEqual(self.resistor.stock_quantity, 2)

        record = self.resistor.stock_records.get()
        self.assertEqual(record.quantity, -3)
        self.assertEqual(record.quantity_after, 2)

    def test_stock_out_cannot_exceed_quantity(self):
        response = self.client.post(
            reverse("components:component_stock", args=[self.resistor.pk]),
            {"record_type": "OUT", "quantity": 100},
            follow=True,
        )
        self.resistor.refresh_from_db()
        self.assertEqual(self.resistor.stock_quantity, 5)
        self.assertFalse(self.resistor.stock_records.exists())
        self.assertContains(response, "库存不足")

    def test_stock_adjust_accepts_negative_quantity(self):
        self.client.post(
            reverse("components:component_stock", args=[self.resistor.pk]),
            {"record_type": "ADJUST", "quantity": -2, "remark": "盘亏"},
        )
        self.resistor.refresh_from_db()
        self.assertEqual(self.resistor.stock_quantity, 3)
        self.assertEqual(self.resistor.stock_records.get().quantity, -2)

    def test_stock_out_rejects_negative_input(self):
        response = self.client.post(
            reverse("components:component_stock", args=[self.resistor.pk]),
            {"record_type": "OUT", "quantity": -5},
            follow=True,
        )
        self.assertContains(response, "请填写正数数量")
        self.assertFalse(self.resistor.stock_records.exists())

    def test_stock_endpoint_requires_post(self):
        response = self.client.get(
            reverse("components:component_stock", args=[self.resistor.pk])
        )
        self.assertEqual(response.status_code, 405)

    def test_create_page_renders(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("components:component_create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "新增元件")
        self.assertContains(response, 'name="initial_stock"')
        self.assertContains(response, 'name="category_path"')
        self.assertContains(response, "categorySuggestions")
        self.assertContains(response, reverse("components:category_search"))
        # {{ csrf_input }} 由 Django Jinja2 后端注入
        self.assertContains(response, "csrfmiddlewaretoken")

    def test_create_page_renders_uid_input(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("components:component_create"))
        self.assertContains(response, 'name="uid"')
        self.assertContains(response, "留空则自动生成")

    def test_create_component_with_manual_uid(self):
        self.client.force_login(self.superuser)
        manual_uid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        response = self.client.post(
            reverse("components:component_create"),
            self.form_data(uid=manual_uid),
        )
        component = Component.objects.get(model_number="RC0603-4K7")

        self.assertRedirects(
            response, reverse("components:component_detail", args=[component.pk])
        )
        self.assertEqual(str(component.uid), manual_uid)

    def test_normal_user_cannot_open_create_page(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("components:component_create"))
        self.assertEqual(response.status_code, 403)

    def test_normal_user_cannot_create_component(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("components:component_create"), self.form_data()
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Component.objects.filter(model_number="RC0603-4K7").exists())

    def test_create_entry_hidden_from_normal_user(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("components:component_list"))
        self.assertNotContains(response, "新增元件")
        self.assertNotContains(response, reverse("components:component_create"))

    def test_create_entry_visible_for_superuser(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("components:component_list"))
        self.assertContains(response, "新增元件")
        self.assertContains(response, reverse("components:component_create"))

    def test_normal_user_cannot_modify_components(self):
        self.client.force_login(self.user)
        self.assertEqual(
            self.client.get(
                reverse("components:component_edit", args=[self.resistor.pk]),
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(
                reverse("components:component_delete", args=[self.resistor.pk]),
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("components:component_stock", args=[self.resistor.pk]),
                {"record_type": "IN", "quantity": 1},
            ).status_code,
            403,
        )

    def test_ops_admin_can_read_but_cannot_modify_components(self):
        ops = get_user_model().objects.create_superuser(
            "component-ops", "ops@example.com", "test-pass-123",
        )
        self.client.force_login(ops)
        self.assertEqual(
            self.client.get(reverse("components:component_list")).status_code, 200,
        )
        self.assertEqual(
            self.client.get(reverse("components:component_create")).status_code, 403,
        )
        self.assertEqual(
            self.client.get(
                reverse("components:component_edit", args=[self.resistor.pk]),
            ).status_code,
            403,
        )

    def test_delete_confirm_page_renders(self):
        response = self.client.get(
            reverse("components:component_delete", args=[self.resistor.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "确认删除")

    def test_detail_page_lists_records(self):
        StockRecord.objects.create(
            component=self.resistor, record_type=StockRecord.RecordType.IN,
            quantity=10, quantity_after=15, operator=self.user, remark="首次入库",
        )
        self.resistor.extra_specs = {"温度系数": "±100ppm"}
        self.resistor.save(update_fields=["extra_specs"])
        response = self.client.get(
            reverse("components:component_detail", args=[self.resistor.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "出入库流水")
        self.assertContains(response, "登记出入库")
        self.assertContains(response, "首次入库")
        self.assertContains(response, "温度系数")
        # 类型徽章由 record_type_badge() 渲染
        self.assertContains(response, "bg-success-subtle")


class StockRecordListViewTests(TestCase):
    """库存流水页：仅展示数量变动、操作人与筛选条件。"""

    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.alice = user_model.objects.create_user(
            username="alice", password="test-pass-123"
        )
        cls.bob = user_model.objects.create_user(
            username="bob", password="test-pass-123"
        )
        cls.category = Category.objects.create(name="电阻", code="RES")
        cls.resistor = Component.objects.create(
            name="贴片电阻 10kΩ", model_number="RC0603-10K",
            category=cls.category, package="0603",
            stock_quantity=7, safety_stock=5,
        )
        cls.capacitor = Component.objects.create(
            name="贴片电容 100nF", model_number="CC0603-100N",
            category=cls.category, package="0603",
            stock_quantity=2, safety_stock=5,
        )
        cls.in_record = StockRecord.objects.create(
            component=cls.resistor, record_type=StockRecord.RecordType.IN,
            quantity=10, quantity_after=10, operator=cls.alice,
            remark="采购入库", batch_number="BATCH-IN",
        )
        cls.out_record = StockRecord.objects.create(
            component=cls.resistor, record_type=StockRecord.RecordType.OUT,
            quantity=-3, quantity_after=7, operator=cls.bob,
            remark="生产领用",
        )
        cls.adjust_record = StockRecord.objects.create(
            component=cls.capacitor, record_type=StockRecord.RecordType.ADJUST,
            quantity=2, quantity_after=2, operator=cls.bob,
            remark="盘盈调整", storage_location="A柜-01格",
        )
        cls.zero_record = StockRecord.objects.create(
            component=cls.resistor, record_type=StockRecord.RecordType.ADJUST,
            quantity=0, quantity_after=7, operator=cls.alice,
            remark="零变动不应显示",
        )
        StockRecord.objects.filter(pk=cls.in_record.pk).update(
            created_at=datetime(2026, 1, 1, 10, 0),
        )
        StockRecord.objects.filter(pk=cls.out_record.pk).update(
            created_at=datetime(2026, 1, 2, 11, 0),
        )
        StockRecord.objects.filter(pk=cls.adjust_record.pk).update(
            created_at=datetime(2026, 1, 3, 12, 0),
        )

    def setUp(self):
        self.client.force_login(self.alice)

    def test_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("components:stock_record_list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/accounts/login/", response["Location"])

    def test_lists_only_quantity_changes_with_operator(self):
        response = self.client.get(reverse("components:stock_record_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "库存流水")
        self.assertContains(response, "共 <strong class=\"text-dark\">3</strong> 条库存变动记录")
        self.assertContains(response, "alice")
        self.assertContains(response, "bob")
        self.assertContains(response, "采购入库")
        self.assertContains(response, "生产领用")
        self.assertContains(response, "盘盈调整")
        self.assertNotContains(response, "零变动不应显示")

    def test_filters_by_record_type(self):
        response = self.client.get(
            reverse("components:stock_record_list"),
            {"record_type": StockRecord.RecordType.OUT},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "生产领用")
        self.assertNotContains(response, "采购入库")
        self.assertNotContains(response, "盘盈调整")

    def test_filters_by_operator(self):
        response = self.client.get(
            reverse("components:stock_record_list"),
            {"operator": self.alice.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "采购入库")
        self.assertNotContains(response, "生产领用")
        self.assertNotContains(response, "盘盈调整")
        self.assertContains(response, "共 <strong class=\"text-dark\">1</strong> 条库存变动记录")

    def test_keyword_matches_component_and_operator(self):
        response = self.client.get(
            reverse("components:stock_record_list"), {"q": "盘盈"},
        )
        self.assertContains(response, "盘盈调整")
        self.assertNotContains(response, "采购入库")

        response = self.client.get(
            reverse("components:stock_record_list"), {"q": "bob"},
        )
        self.assertContains(response, "生产领用")
        self.assertContains(response, "盘盈调整")
        self.assertNotContains(response, "采购入库")

    def test_filters_by_component(self):
        response = self.client.get(
            reverse("components:stock_record_list"),
            {"component": self.capacitor.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "盘盈调整")
        self.assertContains(response, "当前仅显示元件")
        self.assertNotContains(response, "采购入库")
        self.assertNotContains(response, "生产领用")

    def test_filters_by_date_range(self):
        response = self.client.get(
            reverse("components:stock_record_list"),
            {"start_date": "2026-01-02"},
        )
        self.assertContains(response, "生产领用")
        self.assertContains(response, "盘盈调整")
        self.assertNotContains(response, "采购入库")

        response = self.client.get(
            reverse("components:stock_record_list"),
            {"end_date": "2026-01-01"},
        )
        self.assertContains(response, "采购入库")
        self.assertNotContains(response, "生产领用")
        self.assertNotContains(response, "盘盈调整")

    def test_invalid_filters_are_ignored(self):
        response = self.client.get(
            reverse("components:stock_record_list"),
            {"record_type": "BOGUS", "operator": "x", "start_date": "not-a-date"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "共 <strong class=\"text-dark\">3</strong> 条库存变动记录")


class ComponentImportViewTests(TestCase):
    """批量导入页面：模板下载、成功导入与逐行错误。"""

    @classmethod
    def setUpTestData(cls):
        cls.superuser = create_warehouse_user(
            "import-root", email="import@example.com",
        )
        cls.user = get_user_model().objects.create_user(
            username="import-user", password="test-pass-123",
        )
        cls.category = Category.objects.create(name="电阻")

    def setUp(self):
        self.client.force_login(self.superuser)

    def test_import_page_renders(self):
        response = self.client.get(reverse("components:component_import"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "批量导入元件")
        self.assertContains(response, "下载导入模板")
        self.assertContains(response, 'enctype="multipart/form-data"')

    def test_template_download(self):
        response = self.client.get(reverse("components:component_import_template"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertIn("filename*=UTF-8''", response["Content-Disposition"])

    def test_import_creates_component_with_initial_stock(self):
        upload = build_import_file([import_row()])
        response = self.client.post(
            reverse("components:component_import"), {"file": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "导入结果")
        component = Component.objects.get(model_number="IMP-1")
        self.assertEqual(component.name, "导入电阻")
        self.assertEqual(component.category, self.category)
        self.assertEqual(component.stock_quantity, 10)
        self.assertEqual(component.extra_specs, {"温度系数": "±100ppm"})
        self.assertEqual(component.stock_records.get().quantity, 10)

    def test_import_reports_row_errors(self):
        upload = build_import_file([import_row(category="不存在的品类")])
        response = self.client.post(
            reverse("components:component_import"), {"file": upload},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "失败")
        self.assertContains(response, "不存在")
        self.assertFalse(Component.objects.filter(model_number="IMP-1").exists())

    def test_normal_user_cannot_import(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("components:component_import"))
        self.assertEqual(response.status_code, 403)


class ComponentBulkDeleteViewTests(TestCase):
    """列表页批量删除（直接从数据库移除）。"""

    @classmethod
    def setUpTestData(cls):
        cls.user = create_warehouse_user("bulk-user")
        cls.category = Category.objects.create(name="批量测试品类")
        cls.first = Component.objects.create(
            name="批量元件一", model_number="BULK-DEL-1", category=cls.category,
        )
        cls.second = Component.objects.create(
            name="批量元件二", model_number="BULK-DEL-2", category=cls.category,
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_bulk_delete_multiple(self):
        response = self.client.post(
            reverse("components:component_bulk_delete"),
            {"component_ids": [self.first.pk, self.second.pk]},
        )
        self.assertRedirects(response, reverse("components:component_list"))

        self.assertFalse(Component.objects.filter(pk=self.first.pk).exists())
        self.assertFalse(Component.objects.filter(pk=self.second.pk).exists())

    def test_bulk_delete_single(self):
        self.client.post(
            reverse("components:component_bulk_delete"),
            {"component_ids": [self.first.pk]},
        )
        self.assertFalse(Component.objects.filter(pk=self.first.pk).exists())
        self.assertTrue(Component.objects.filter(pk=self.second.pk).exists())

    def test_bulk_delete_requires_post(self):
        response = self.client.get(reverse("components:component_bulk_delete"))
        self.assertEqual(response.status_code, 405)

    def test_empty_selection_does_nothing(self):
        response = self.client.post(
            reverse("components:component_bulk_delete"), {}
        )
        self.assertRedirects(response, reverse("components:component_list"))
        self.assertTrue(Component.objects.filter(pk=self.first.pk).exists())

