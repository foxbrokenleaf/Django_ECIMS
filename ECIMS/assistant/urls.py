"""AI 库存助手路由。"""

from django.urls import path

from . import views

app_name = "assistant"

urlpatterns = [
    path("", views.ai_chat, name="chat"),
    path("settings/", views.ai_settings, name="settings"),
]
