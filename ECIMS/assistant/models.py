"""AI 库存助手：每个用户独立配置自己的 AI 接口。"""

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class AIUserConfig(models.Model):
    """用户自己的 OpenAI 兼容接口配置。

    说明：``api_key`` 需要可逆保存才能调用接口，当前直接存数据库；
    请限制数据库文件访问权限，不要把 ``db.sqlite3`` 公开或提交到公共仓库。
    """

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        verbose_name="用户",
        on_delete=models.CASCADE,
        related_name="ai_config",
    )
    api_base_url = models.CharField(
        "接口地址", max_length=255, blank=True,
        help_text="OpenAI 兼容接口，如 https://api.deepseek.com/v1",
    )
    api_key = models.CharField("API Key", max_length=500, blank=True)
    model = models.CharField(
        "模型", max_length=100, default="deepseek-chat", blank=True,
    )
    temperature = models.FloatField(
        "温度", default=0.3,
        validators=[MinValueValidator(0.0), MaxValueValidator(2.0)],
    )
    max_tokens = models.PositiveIntegerField(
        "最大输出 tokens", default=800,
        validators=[MinValueValidator(1), MaxValueValidator(4000)],
    )
    timeout = models.PositiveIntegerField(
        "超时（秒）", default=30,
        validators=[MinValueValidator(1), MaxValueValidator(120)],
    )
    is_active = models.BooleanField("启用", default=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "AI 接口配置"
        verbose_name_plural = "AI 接口配置"

    def __str__(self):
        return f"{self.user} · {self.model or '未配置'}"

    @property
    def is_configured(self):
        return bool(self.api_base_url.strip() and self.model.strip())
