from django.conf import settings
from django.db import models


class UserProfile(models.Model):
    """扩展 Django 用户，保存业务账户类型。"""

    class Role(models.TextChoices):
        NORMAL = "normal", "普通用户"
        WAREHOUSE = "warehouse", "仓库管理员"
        OPS = "ops", "运维管理员"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="用户",
        on_delete=models.CASCADE,
        related_name="profile",
    )
    role = models.CharField(
        "账户类型", max_length=20, choices=Role.choices, default=Role.NORMAL,
    )
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "账户类型"
        verbose_name_plural = "账户类型"

    def __str__(self):
        return f"{self.user} · {self.get_role_display()}"
