"""存放管理测试：容器 CRUD、搜索与元件分配。"""

from io import BytesIO

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from openpyxl import load_workbook

from accounts.roles import Role, set_role

from .models import Category, Component, StorageContainer

User = get_user_model()


def create_warehouse_user(username):
    user = User.objects.create_user(username=username, password="test-pass-123")
    set_role(user, Role.WAREHOUSE)
    return user


class StorageContainerTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = create_warehouse_user("storage-user")
        cls.category = Category.objects.create(name="电阻")
        cls.component = Component.objects.create(
            name="贴片电阻", model_number="ST-R-1", category=cls.category,
            package="0603",
        )
        cls.other = Component.objects.create(
            name="贴片电容", model_number="ST-C-1", category=cls.category,
            package="0805",
        )

    def setUp(self):
        self.client.force_login(self.user)

    def create_container(self, **overrides):
        data = {
            "name": "A柜-01",
            "storage_grid": "A柜-1层-01格",
            "description": "",
            "uid": "",
        }
        data.update(overrides)
        return self.client.post(
            reverse("components:storage_container_create"), data,
        )

    def test_container_uuid_generated(self):
        response = self.create_container()
        self.assertEqual(response.status_code, 302)
        container = StorageContainer.objects.get(name="A柜-01")
        self.assertIsNotNone(container.uid)
        self.assertEqual(container.storage_grid, "A柜-1层-01格")

    def test_container_manual_uuid(self):
        manual = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
        self.create_container(name="手动 UUID 容器", uid=manual)
        container = StorageContainer.objects.get(name="手动 UUID 容器")
        self.assertEqual(str(container.uid), manual)

    def test_container_list_and_search(self):
        container = StorageContainer.objects.create(
            name="搜索容器", storage_grid="B柜-02",
        )
        response = self.client.get(
            reverse("components:storage_container_list"), {"q": "B柜"},
        )
        self.assertContains(response, container.name)
        self.assertContains(response, "B柜-02")

    def test_container_list_has_page_jump(self):
        for index in range(25):
            StorageContainer.objects.create(name=f"分页容器 {index:02d}")
        response = self.client.get(reverse("components:storage_container_list"))
        self.assertContains(response, 'name="page"')
        self.assertContains(response, "跳转")

    def test_container_search_endpoint(self):
        container = StorageContainer.objects.create(
            name="接口容器", storage_grid="C柜-03",
        )
        response = self.client.get(
            reverse("components:storage_container_search"), {"q": "接口"},
        )
        payload = response.json()
        self.assertEqual(payload["results"][0]["id"], container.pk)
        self.assertEqual(payload["results"][0]["storage_grid"], "C柜-03")

    def test_edit_container_updates_assigned_location(self):
        container = StorageContainer.objects.create(
            name="旧容器", storage_grid="旧格",
        )
        self.component.storage_container = container
        self.component.storage_location = "旧格"
        self.component.save(update_fields=["storage_container", "storage_location"])

        response = self.client.post(
            reverse("components:storage_container_edit", args=[container.pk]),
            {
                "name": "新容器",
                "storage_grid": "新格",
                "description": "",
                "uid": str(container.uid),
            },
        )
        self.assertEqual(response.status_code, 302)
        self.component.refresh_from_db()
        self.assertEqual(self.component.storage_location, "新格")

    def test_delete_container_unassigns_components(self):
        container = StorageContainer.objects.create(
            name="待删容器", storage_grid="待删格",
        )
        self.component.storage_container = container
        self.component.storage_location = "待删格"
        self.component.save(update_fields=["storage_container", "storage_location"])

        response = self.client.post(
            reverse("components:storage_container_delete", args=[container.pk]),
        )
        self.assertEqual(response.status_code, 302)
        self.assertFalse(StorageContainer.objects.filter(pk=container.pk).exists())
        self.component.refresh_from_db()
        self.assertIsNone(self.component.storage_container_id)
        self.assertEqual(self.component.storage_location, "")

    def test_workspace_lists_left_and_right(self):
        container = StorageContainer.objects.create(name="工作台容器")
        self.other.storage_container = container
        self.other.save(update_fields=["storage_container"])

        response = self.client.get(
            reverse("components:storage_workspace"),
            {"container": container.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "贴片电阻")
        self.assertContains(response, "贴片电容")
        self.assertContains(response, "库存元件")
        self.assertContains(response, "已存放元件")

    def test_workspace_with_pagination_renders(self):
        container = StorageContainer.objects.create(name="分页工作台")
        for index in range(25):
            Component.objects.create(
                name=f"分页元件 {index:02d}",
                model_number=f"PAGE-R-{index:02d}",
                category=self.category,
            )
        response = self.client.get(
            reverse("components:storage_workspace"),
            {"container": container.pk},
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="lpage"')
        self.assertContains(response, "跳转")

    def test_transfer_selected_and_remove(self):
        container = StorageContainer.objects.create(
            name="移动容器", storage_grid="D柜-01",
        )
        response = self.client.post(
            reverse("components:storage_assign"),
            {
                "container": container.pk,
                "action": "move_selected",
                "left_ids": [self.component.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.component.refresh_from_db()
        self.assertEqual(self.component.storage_container, container)
        self.assertEqual(self.component.storage_location, "D柜-01")

        response = self.client.post(
            reverse("components:storage_assign"),
            {
                "container": container.pk,
                "action": "remove_selected",
                "right_ids": [self.component.pk],
            },
        )
        self.assertEqual(response.status_code, 302)
        self.component.refresh_from_db()
        self.assertIsNone(self.component.storage_container_id)

    def test_move_all_and_remove_all_with_filters(self):
        container = StorageContainer.objects.create(name="批量容器")
        self.client.post(
            reverse("components:storage_assign"),
            {
                "container": container.pk,
                "action": "move_all",
                "left_package": "0603",
            },
        )
        self.component.refresh_from_db()
        self.other.refresh_from_db()
        self.assertEqual(self.component.storage_container, container)
        self.assertIsNone(self.other.storage_container_id)

        self.client.post(
            reverse("components:storage_assign"),
            {
                "container": container.pk,
                "action": "remove_all",
                "right_package": "0603",
            },
        )
        self.component.refresh_from_db()
        self.assertIsNone(self.component.storage_container_id)

    def test_move_single_by_double_click_action(self):
        container = StorageContainer.objects.create(name="双击容器")
        response = self.client.post(
            reverse("components:storage_assign"),
            {
                "container": container.pk,
                "action": "move_single",
                "component_id": self.component.pk,
            },
        )
        self.assertEqual(response.status_code, 302)
        self.component.refresh_from_db()
        self.assertEqual(self.component.storage_container, container)

    def test_export_container_components(self):
        container = StorageContainer.objects.create(
            name="导出容器", storage_grid="E柜-01",
        )
        self.component.storage_container = container
        self.component.save(update_fields=["storage_container"])

        response = self.client.get(
            reverse("components:storage_export", args=[container.pk]),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("spreadsheetml", response["Content-Type"])
        sheet = load_workbook(BytesIO(response.content)).active
        headers = [cell.value for cell in sheet[1]]
        self.assertIn("存放容器", headers)
        self.assertIn("存储格", headers)
        rows = list(sheet.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][headers.index("存放容器")], "导出容器")
        self.assertEqual(rows[0][headers.index("存储格")], "E柜-01")
        self.assertEqual(rows[0][headers.index("元件名称")], "贴片电阻")

    def test_export_container_honours_right_filter(self):
        container = StorageContainer.objects.create(name="筛选导出容器")
        self.component.storage_container = container
        self.other.storage_container = container
        self.component.save(update_fields=["storage_container"])
        self.other.save(update_fields=["storage_container"])

        response = self.client.get(
            reverse("components:storage_export", args=[container.pk]),
            {"right_package": "0603"},
        )
        sheet = load_workbook(BytesIO(response.content)).active
        headers = [cell.value for cell in sheet[1]]
        rows = list(sheet.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][headers.index("元件名称")], "贴片电阻")

    def test_export_all_containers(self):
        first = StorageContainer.objects.create(
            name="全部导出 A", storage_grid="A-01",
        )
        second = StorageContainer.objects.create(
            name="全部导出 B", storage_grid="B-01",
        )
        StorageContainer.objects.create(name="空容器")
        self.component.storage_container = first
        self.other.storage_container = second
        self.component.save(update_fields=["storage_container"])
        self.other.save(update_fields=["storage_container"])

        response = self.client.get(reverse("components:storage_export_all"))
        self.assertEqual(response.status_code, 200)
        workbook = load_workbook(BytesIO(response.content))
        self.assertEqual(workbook.sheetnames, ["容器汇总", "全部存放元件"])

        summary = workbook["容器汇总"]
        summary_rows = list(summary.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(summary_rows), 3)
        self.assertIn("空容器", [row[1] for row in summary_rows])
        self.assertIn("全部导出 A", [row[1] for row in summary_rows])

        detail = workbook["全部存放元件"]
        detail_rows = list(detail.iter_rows(min_row=2, values_only=True))
        self.assertEqual(len(detail_rows), 2)
        containers = {row[1] for row in detail_rows}
        self.assertEqual(containers, {"全部导出 A", "全部导出 B"})

    def test_workspace_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("components:storage_workspace"))
        self.assertEqual(response.status_code, 302)
