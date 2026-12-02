"""API 令牌后台：只读展示，删除即吊销。"""

from django.contrib import admin

from .models import ApiToken


@admin.register(ApiToken)
class ApiTokenAdmin(admin.ModelAdmin):
    list_display = ("user", "created_at", "last_used_at", "expires_at")
    list_filter = ("created_at",)
    search_fields = ("user__username",)
    date_hierarchy = "created_at"
    readonly_fields = (
        "user", "key_hash", "created_at", "last_used_at", "expires_at",
    )

    def has_add_permission(self, request):
        # 令牌只能通过登录接口签发
        return False
