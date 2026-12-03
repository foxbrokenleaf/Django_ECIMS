"""AI 库存助手测试：上下文组装、个人配置、对话服务与页面。"""

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from components.models import Category, Component

from .models import AIUserConfig
from .services import AIConfigError, AIRequestError, build_inventory_context, chat

AI_CONFIG = {
    "api_base_url": "https://ai.example.test/v1",
    "api_key": "test-key",
    "model": "test-model",
}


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


class AssistantViewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="ai-user", password="test-pass-123",
        )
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
