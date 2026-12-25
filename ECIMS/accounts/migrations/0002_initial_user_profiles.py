from django.conf import settings
from django.db import migrations


def create_profiles(apps, schema_editor):
    User = apps.get_model("auth", "User")
    UserProfile = apps.get_model("accounts", "UserProfile")

    for user in User.objects.all().iterator():
        if UserProfile.objects.filter(user_id=user.pk).exists():
            continue
        if user.is_superuser:
            role = "ops"
        elif user.is_staff:
            role = "warehouse"
        else:
            role = "normal"
        UserProfile.objects.create(user_id=user.pk, role=role)
        # 旧的 is_staff 只用于审批，现由账户类型控制；
        # 运维管理员保留超级用户后台权限。
        if user.is_staff and not user.is_superuser:
            user.is_staff = False
            user.save(update_fields=["is_staff"])


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(create_profiles, migrations.RunPython.noop),
    ]
