"""账户类型与按角色判断权限的助手函数。

三层账户类型：
- 普通用户（normal）：查询库存、提交/查看自己的申请；
- 仓库管理员（warehouse）：维护业务数据、审批申请、导出标签；
- 运维管理员（ops）：用户管理、更新固件、系统配置；业务数据只读。
"""

from django.contrib.auth import get_user_model
from django.utils.html import format_html

from .models import UserProfile

Role = UserProfile.Role
NORMAL = Role.NORMAL
WAREHOUSE = Role.WAREHOUSE
OPS = Role.OPS


def _legacy_role(user):
    """没有 profile 时按旧的 is_superuser/is_staff 推断并补建 profile。"""
    if user.is_superuser:
        role = OPS
    elif user.is_staff:
        role = WAREHOUSE
    else:
        role = NORMAL
    profile, _created = UserProfile.objects.get_or_create(
        user=user, defaults={"role": role},
    )
    user.profile = profile
    return profile.role


def get_role(user):
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    try:
        return user.profile.role
    except UserProfile.DoesNotExist:
        return _legacy_role(user)


def role_display(user):
    role = get_role(user)
    if role is None:
        return ""
    return Role(role).label


def role_badge(user):
    role = get_role(user)
    if role is None:
        return ""
    styles = {
        NORMAL: "secondary",
        WAREHOUSE: "primary",
        OPS: "danger",
    }
    color = styles.get(role, "secondary")
    return format_html(
        '<span class="badge bg-{}-subtle text-{} border border-{}-subtle">{}</span>',
        color, color, color, Role(role).label,
    )


def is_normal_user(user):
    return get_role(user) == NORMAL


def is_warehouse_admin(user):
    return get_role(user) == WAREHOUSE


def is_ops_admin(user):
    return get_role(user) == OPS


def is_approver(user):
    """只有仓库管理员可以审批申请。"""
    return is_warehouse_admin(user)


def can_view_all_applications(user):
    """仓库管理员和运维管理员可以查看全部申请；运维管理员只读。"""
    return get_role(user) in {WAREHOUSE, OPS}


def can_manage_business(user):
    """只有仓库管理员可以修改业务数据。"""
    return is_warehouse_admin(user)


def can_export_labels(user):
    """仓库管理员与运维管理员可导出标签（运维管理员只读）。"""
    return get_role(user) in {WAREHOUSE, OPS}


def set_role(user, role):
    """设置用户账户类型，并同步 Django 后台权限标记。"""
    profile, _created = UserProfile.objects.get_or_create(
        user=user, defaults={"role": role},
    )
    profile.role = role
    profile.save(update_fields=["role", "updated_at"])
    user.profile = profile
    if role == OPS:
        changed = []
        if not user.is_superuser:
            user.is_superuser = True
            changed.append("is_superuser")
        if not user.is_staff:
            user.is_staff = True
            changed.append("is_staff")
        if changed:
            user.save(update_fields=changed)
    else:
        changed = []
        if user.is_superuser:
            user.is_superuser = False
            changed.append("is_superuser")
        if user.is_staff:
            user.is_staff = False
            changed.append("is_staff")
        if changed:
            user.save(update_fields=changed)
    return profile


def create_user_with_role(username, email, password, role):
    """创建指定账户类型的用户。"""
    User = get_user_model()
    if role == OPS:
        user = User.objects.create_superuser(
            username=username, email=email, password=password,
        )
    else:
        user = User.objects.create_user(
            username=username, email=email, password=password,
        )
    set_role(user, role)
    return user
