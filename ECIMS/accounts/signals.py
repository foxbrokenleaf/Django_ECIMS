"""用户创建时自动补建账户类型 profile。"""

from django.contrib.auth import get_user_model
from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import UserProfile


@receiver(post_save, sender=get_user_model())
def ensure_user_profile(sender, instance, created, raw=False, **kwargs):
    if raw or not created:
        return
    if instance.is_superuser:
        role = UserProfile.Role.OPS
    elif instance.is_staff:
        role = UserProfile.Role.WAREHOUSE
    else:
        role = UserProfile.Role.NORMAL
    UserProfile.objects.get_or_create(
        user=instance, defaults={"role": role},
    )
