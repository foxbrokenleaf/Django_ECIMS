"""AI 库存助手测试：上下文组装、个人配置、对话服务与页面。"""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from accounts.roles import Role, set_role
from components.models import Category, Component

from .models import AIUserConfig
from .rendering import parse_answer_segments, render_answer_segments
from .services import (
    AIConfigError,
    AIRequestError,
    build_inventory_context,
    chat,
    normalize_units,
    standardize_component_name,
    suggest_component,
)

AI_CONFIG = {
    "api_base_url": "https://ai.example.test/v1",
    "api_key": "test-key",
    "model": "test-model",
}


class AssistantRenderingTests(SimpleTestCase):
    """AI 回答分段与表格渲染。"""

    def test_splits_segments_and_renders_table(self):
        content = (
            "# 优先处理清单\n\n"
            "## 结论\n\n"
            "- **XC7Z010** 库存仅 1 个\n"
            "- **RK3308B** 无缓冲\n\n"
            "## 明细\n\n"
            "| 型号 | 当前库存 | 安全库存 |\n"
            "|---|---:|---:|\n"
            "| XC7Z010 | 1 | 1 |\n"
            "| EP4CE6 | 0 | 5 |\n"
        )
        segments = parse_answer_segments(content)
        titles = [segment["title"] for segment in segments]
        self.assertIn("结论", titles)
        self.assertIn("明细", titles)
        table_segment = next(segment for segment in segments if segment["title"] == "明细")
        self.assertEqual(table_segment["blocks"][0]["type"], "table")
        self.assertEqual(table_segment["blocks"][0]["headers"], ["型号", "当前库存", "安全库存"])
        self.assertEqual(len(table_segment["blocks"][0]["rows"]), 2)

        rendered = "".join(
            segment["html"] for segment in render_answer_segments(content)
        )
        self.assertIn("<table", rendered)
        self.assertIn("<strong>XC7Z010</strong>", rendered)
        self.assertIn("<li>", rendered)
        self.assertNotIn("| XC7Z010 |", rendered)

    def test_escapes_html_and_renders_plain_text(self):
        rendered = "".join(
            segment["html"]
            for segment in render_answer_segments("<script>alert(1)</script>")
        )
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)

        segments = parse_answer_segments("只有一段普通回答")
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0]["title"], "")
        self.assertEqual(segments[0]["blocks"][0]["type"], "paragraph")


class AssistantServiceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="ai-service-user", password="test-pass-123",
        )
        cls.config = AIUserConfig.objects.create(
            user=cls.user, **AI_CONFIG,
        )
        cls.category = Category.objects.create(name="电阻")
        cls.component = Component.objects.create(
            name="贴片电阻 10kΩ", model_number="RC0603-10K",
            category=cls.category, stock_quantity=1, safety_stock=5,
            unit="个", supplier="立创商城",
        )

    def test_inventory_context_contains_low_stock(self):
        context = build_inventory_context()
        self.assertIn("RC0603-10K", context)
        self.assertIn("低库存元件数：1", context)
        self.assertIn("立创商城", context)

    def test_chat_sends_context_and_history(self):
        captured = {}

        def fake_post(messages, config):
            captured["messages"] = messages
            captured["config"] = config
            return {"answer": "建议补货 4 个", "model": "test-model", "usage": None}

        with patch("assistant.services._post_chat", side_effect=fake_post):
            result = chat("如何补货？", [
                {"role": "user", "content": "上一个问题"},
                {"role": "assistant", "content": "上一个回答"},
            ], user=self.user)

        self.assertEqual(result["answer"], "建议补货 4 个")
        self.assertEqual(captured["config"], self.config)
        messages = captured["messages"]
        self.assertEqual(messages[0]["role"], "system")
        self.assertIn("RC0603-10K", messages[0]["content"])
        self.assertEqual(messages[1]["content"], "上一个问题")
        self.assertEqual(messages[-1]["content"], "如何补货？")

    def test_chat_requires_user_config(self):
        other = get_user_model().objects.create_user(
            username="ai-no-config", password="test-pass-123",
        )
        with self.assertRaises(AIConfigError) as context:
            chat("分析库存", user=other)
        self.assertIn("尚未配置", str(context.exception))

    def test_chat_rejects_empty_message(self):
        with self.assertRaises(AIRequestError):
            chat("   ", user=self.user)

    def test_normalize_units_converts_micro_and_preserves_mega_milli(self):
        text = "1uF 10uH 1uΩ 1uA 1mF 1MF 1mΩ 1MΩ 1µF"
        self.assertEqual(
            normalize_units(text),
            "1μF 10μH 1μΩ 1μA 1mF 1MF 1mΩ 1MΩ 1μF",
        )

    def test_standardize_component_name(self):
        capacitor = {
            "name": "贴片电容",
            "value": "1uF",
            "package": "0402",
            "category_path": "无源元件/贴片电容",
            "description": "",
        }
        resistor = {
            "name": "贴片电阻",
            "value": "10kΩ",
            "package": "0603",
            "category_path": "无源元件/贴片电阻",
            "description": "",
        }
        self.assertEqual(
            standardize_component_name(capacitor), "C0402 1μF",
        )
        self.assertEqual(
            standardize_component_name(resistor), "R0603 10kΩ",
        )

    def test_suggest_component_standardizes_name_and_units(self):
        answer = (
            '{"name":"贴片电容 1uF 0402","value":"1uF","package":"0402",'
            '"category_path":"无源元件/贴片电容"}'
        )
        with patch("assistant.services._post_chat", return_value={
            "answer": answer, "model": "test-model", "usage": None,
        }):
            draft = suggest_component("贴片电容 1uF 0402", user=self.user)

        self.assertEqual(draft["name"], "C0402 1μF")
        self.assertEqual(draft["value"], "1μF")

    def test_suggest_component_parses_fenced_json(self):
        answer = """```json
        {"name": "贴片电阻", "model_number": "", "package": "0603",
         "value": "10kΩ", "category_path": "无源元件/贴片电阻",
         "unit": "个", "safety_stock": 5, "reference_price": "0.0100"}
        ```"""

        with patch("assistant.services._post_chat", return_value={
            "answer": answer, "model": "test-model", "usage": None,
        }):
            draft = suggest_component("贴片电阻 0603 10kΩ", user=self.user)

        self.assertEqual(draft["name"], "R0603 10kΩ")
        self.assertEqual(draft["package"], "0603")
        self.assertEqual(draft["category_path"], "无源元件/贴片电阻")
        self.assertEqual(draft["safety_stock"], "5")
        self.assertEqual(draft["reference_price"], "0.0100")
        self.assertFalse(draft["category_exists"])

    def test_suggest_component_includes_existing_categories(self):
        captured = {}

        def fake_post(messages, config):
            captured["system"] = messages[0]["content"]
            return {
                "answer": '{"name":"电阻","category_path":"电阻"}',
                "model": "test-model",
                "usage": None,
            }

        with patch("assistant.services._post_chat", side_effect=fake_post):
            draft = suggest_component("电阻", user=self.user)

        self.assertIn("当前启用品类列表", captured["system"])
        self.assertIn("- 电阻", captured["system"])
        self.assertTrue(draft["category_exists"])
        self.assertEqual(draft["category_path"], "电阻")


class AssistantViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="ai-user", password="test-pass-123",
        )
        cls.superuser = get_user_model().objects.create_user(
            username="ai-root", email="ai@example.com", password="test-pass-123",
        )
        set_role(cls.superuser, Role.WAREHOUSE)
        cls.category = Category.objects.create(name="电阻")
        Component.objects.create(
            name="贴片电阻", model_number="AI-R-1", category=cls.category,
            stock_quantity=1, safety_stock=5,
        )

    def test_page_requires_login(self):
        response = self.client.get(reverse("assistant:chat"))
        self.assertEqual(response.status_code, 302)

    def test_page_renders(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("assistant:chat"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "AI 库存助手")
        self.assertContains(response, "去配置我的 AI 接口")

    def test_post_stores_history(self):
        self.client.force_login(self.user)
        with patch("assistant.views.chat", return_value={
            "answer": "建议补货", "model": "test-model", "usage": None,
        }):
            response = self.client.post(
                reverse("assistant:chat"), {"message": "怎么补货"},
            )

        self.assertRedirects(response, reverse("assistant:chat"))
        history = self.client.session["ai_chat_history"]
        self.assertEqual(history[0], {"role": "user", "content": "怎么补货"})
        self.assertEqual(history[1]["role"], "assistant")
        self.assertEqual(history[1]["content"], "建议补货")

    def test_renders_segmented_answer_with_table(self):
        self.client.force_login(self.user)
        answer = (
            "## 结论\n\n优先处理高价值低库存元件。\n\n"
            "## 明细\n\n| 型号 | 库存 |\n|---|---:|\n| AI-R-1 | 1 |"
        )
        with patch("assistant.views.chat", return_value={
            "answer": answer, "model": "test-model", "usage": None,
        }):
            response = self.client.post(
                reverse("assistant:chat"), {"message": "分析库存"}, follow=True,
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<table")
        self.assertContains(response, "AI-R-1")
        self.assertContains(response, "结论")
        self.assertNotContains(response, "# 结论")
        self.assertNotContains(response, "| 型号 |")

    def test_settings_saves_user_config(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("assistant:settings"), {
            "api_base_url": "https://api.example.test/v1",
            "api_key": "user-secret",
            "model": "user-model",
            "temperature": "0.3",
            "max_tokens": "800",
            "timeout": "30",
            "is_active": "on",
        })
        self.assertRedirects(response, reverse("assistant:chat"))

        config = AIUserConfig.objects.get(user=self.user)
        self.assertEqual(config.api_base_url, "https://api.example.test/v1")
        self.assertEqual(config.api_key, "user-secret")
        self.assertEqual(config.model, "user-model")

    def test_settings_keeps_key_when_blank(self):
        AIUserConfig.objects.create(
            user=self.user, api_base_url="https://old.test/v1",
            api_key="old-secret", model="old-model",
        )
        self.client.force_login(self.user)
        self.client.post(reverse("assistant:settings"), {
            "api_base_url": "https://new.test/v1",
            "api_key": "",
            "model": "new-model",
            "temperature": "0.3",
            "max_tokens": "800",
            "timeout": "30",
            "is_active": "on",
        })
        config = AIUserConfig.objects.get(user=self.user)
        self.assertEqual(config.api_key, "old-secret")
        self.assertEqual(config.api_base_url, "https://new.test/v1")

    def test_ai_add_component_requires_superuser(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("assistant:add_component"))
        self.assertEqual(response.status_code, 403)

    def test_ai_add_component_page_renders(self):
        self.client.force_login(self.superuser)
        response = self.client.get(reverse("assistant:add_component"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "让 AI 生成草稿")

    def test_ai_add_component_suggest_shows_confirmation(self):
        self.client.force_login(self.superuser)
        draft = {
            "name": "AI 贴片电阻",
            "model_number": "AI-R-10K",
            "manufacturer": "",
            "package": "0603",
            "value": "10kΩ",
            "tolerance": "",
            "voltage_rating": "",
            "power_rating": "",
            "description": "",
            "category_path": "AI 无源/贴片电阻",
            "unit": "个",
            "safety_stock": "5",
            "reference_price": "0.0100",
        }
        with patch("assistant.views.suggest_component", return_value=draft):
            response = self.client.post(
                reverse("assistant:add_component"),
                {"action": "suggest", "description": "0603 10kΩ 电阻"},
            )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "确认元件信息")
        self.assertContains(response, "AI-R-10K")
        self.assertContains(response, "确认添加到库存")
        self.assertContains(response, "当前品类列表中没有完全匹配项")
        self.assertContains(response, "aiCategoryOptions")

    def test_ai_add_component_requires_confirmation(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("assistant:add_component"),
            {
                "action": "create",
                "name": "未确认元件",
                "model_number": "AI-NO-CONFIRM",
                "category_path": "AI 测试/未确认",
                "mount_type": "SMD",
                "unit": "个",
                "extra_specs": "{}",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Component.objects.filter(model_number="AI-NO-CONFIRM").exists())

    def test_ai_add_component_creates_after_confirmation(self):
        self.client.force_login(self.superuser)
        response = self.client.post(
            reverse("assistant:add_component"),
            {
                "action": "create",
                "confirm": "1",
                "name": "AI 创建电阻",
                "model_number": "AI-CREATE-10K",
                "category_path": "AI 测试/贴片电阻",
                "mount_type": "SMD",
                "package": "0603",
                "value": "10kΩ",
                "unit": "个",
                "safety_stock": "5",
                "initial_stock": "10",
                "reference_price": "0.0100",
                "extra_specs": "{}",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 302)
        component = Component.objects.get(model_number="AI-CREATE-10K")
        self.assertEqual(component.category.full_path, "AI 测试/贴片电阻")
        self.assertEqual(component.stock_quantity, 10)
