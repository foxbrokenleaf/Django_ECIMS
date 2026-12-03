"""AI 接口配置后台。"""

from django.contrib import admin

from .models import AIUserConfig


@admin.register(AIUserConfig)
class AIUserConfigAdmin(admin.ModelAdmin):
    list_display = ("user", "model", "api_base_url", "is_active", "updated_at")
    list_filter = ("is_active", "updated_at")
    search_fields = ("user__username", "api_base_url", "model")
    readonly_fields = ("updated_at",)
