"""移动端 API 访问令牌。

登录成功后返回一次性明文 token，数据库中只保存 SHA-256 摘要；
移动端在后续请求头里携带 ``Authorization: Bearer <token>``。
"""

import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class ApiToken(models.Model):
    """API 访问令牌。"""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="用户",
        on_delete=models.CASCADE,
        related_name="api_tokens",
    )
    key_hash = models.CharField("令牌摘要", max_length=64, unique=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    last_used_at = models.DateTimeField("最近使用", null=True, blank=True)
    expires_at = models.DateTimeField("过期时间", null=True, blank=True)

    class Meta:
        verbose_name = "API 访问令牌"
        verbose_name_plural = "API 访问令牌"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.user} · {self.created_at:%Y-%m-%d %H:%M}"

    @staticmethod
    def hash_key(raw_key):
        """令牌只存摘要，泄漏数据库也无法直接还原明文。"""
        return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()

    @classmethod
    def issue(cls, user):
        """颁发新令牌，返回 ``(token, raw_key)``；raw_key 只出现在登录响应中。"""
        ttl_days = getattr(settings, "API_TOKEN_TTL_DAYS", 30)
        expires_at = None
        if ttl_days:
            expires_at = timezone.now() + timedelta(days=ttl_days)

        raw_key = secrets.token_urlsafe(40)
        token = cls.objects.create(
            user=user,
            key_hash=cls.hash_key(raw_key),
            expires_at=expires_at,
        )
        return token, raw_key

    @property
    def is_expired(self):
        return bool(self.expires_at and self.expires_at <= timezone.now())
