"""accounts 应用视图：账户类型、登录 / 退出、系统更新与登录访问限制。

- 账户类型：普通用户 / 仓库管理员 / 运维管理员，见 accounts.roles；
- user_create() 仅运维管理员可创建任意类型账号；
- system_update() 仅运维管理员可上传 clean 包更新程序；
- login_view() / logout_view() 使用 Django 认证与 session；
- @login_required 限制访问，LOGIN_URL 在 settings.py 中统一配置。
"""

import logging
import tempfile
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .forms import LoginForm, SystemUpdateForm, UserCreateForm
from .models import UserProfile
from .roles import Role, create_user_with_role, is_ops_admin
from .updater import UpdateError, apply_update

logger = logging.getLogger(__name__)

User = get_user_model()


def _safe_next_url(request):
    """读取并校验 next 参数，只允许站内地址，避免开放重定向。"""
    next_url = request.POST.get("next") or request.GET.get("next") or ""
    if next_url and url_has_allowed_host_and_scheme(
        next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url
    return ""


# ------------------------------------------------------------ 首次部署初始化


def first_run_setup(request):
    """首次部署：数据库还没有用户时创建第一个运维管理员。"""

    if User.objects.exists():
        return redirect("accounts:login")

    if request.method == "POST":
        data = request.POST.copy()
        data["account_type"] = Role.OPS
        form = UserCreateForm(data)
        if form.is_valid():
            cleaned = form.cleaned_data
            user = create_user_with_role(
                username=cleaned["username"],
                email=cleaned["email"],
                password=cleaned["password1"],
                role=Role.OPS,
            )
            authenticated = authenticate(
                request,
                username=cleaned["username"],
                password=cleaned["password1"],
            )
            if authenticated is not None:
                login(request, authenticated)
            messages.success(request, "管理员账户创建成功，欢迎使用 ECIMS。")
            return redirect(settings.LOGIN_REDIRECT_URL)
    else:
        form = UserCreateForm(initial={"account_type": Role.OPS})

    return render(request, "accounts/setup.html", {"form": form})


# ------------------------------------------------------------ 系统更新


@login_required(login_url="accounts:login")
def system_update(request):
    """更新固件：仅运维管理员可上传 clean 包并替换程序文件。"""

    if not is_ops_admin(request.user):
        raise PermissionDenied("只有运维管理员可以更新系统。")

    form = SystemUpdateForm(request.POST or None, request.FILES or None)
    result = None
    error = None
    backup_dir = None

    if request.method == "POST" and form.is_valid():
        package = form.cleaned_data["package"]
        suffix = "".join(Path(package.name).suffixes)
        temp_path = None
        try:
            with tempfile.NamedTemporaryFile(
                prefix="ecims-update-upload-", suffix=suffix, delete=False,
            ) as temp_file:
                for chunk in package.chunks():
                    temp_file.write(chunk)
                temp_path = Path(temp_file.name)
            result = apply_update(
                temp_path,
                install_requirements=form.cleaned_data["install_requirements"],
                run_migrations=form.cleaned_data["run_migrations"],
                auto_restart=form.cleaned_data["auto_restart"],
            )
        except UpdateError as exc:
            error = exc.message
            backup_dir = exc.backup_dir
        except Exception as exc:  # noqa: BLE001 - 更新页面不直接抛 500
            logger.exception("系统更新失败")
            error = f"更新过程发生未预期错误：{exc}"
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

    return render(request, "accounts/update.html", {
        "form": form,
        "result": result,
        "error": error,
        "backup_dir": backup_dir,
        "restart_service": getattr(settings, "ECIMS_UPDATE_RESTART_SERVICE", ""),
    })


# ------------------------------------------------------------ 任务一：创建用户


@login_required(login_url="accounts:login")
def user_create(request):
    """创建账号（普通用户 / 仓库管理员 / 运维管理员）：仅运维管理员可操作。"""

    if not is_ops_admin(request.user):
        raise PermissionDenied("只有运维管理员可以创建账号。")

    if request.method == "POST":
        form = UserCreateForm(request.POST)
        if form.is_valid():
            cleaned = form.cleaned_data
            role = cleaned["account_type"]
            user = create_user_with_role(
                username=cleaned["username"],
                email=cleaned["email"],
                password=cleaned["password1"],
                role=role,
            )
            messages.success(
                request,
                f"{UserProfile.Role(role).label}「{user.username}」创建成功。",
            )
            return redirect("accounts:dashboard")
    else:
        form = UserCreateForm()

    return render(request, "accounts/user_form.html", {"form": form})


# ------------------------------------------------------------ 任务二：登录与退出


def login_view(request):
    """登录视图：authenticate() 校验身份，login() 把登录状态写入 Session。"""

    if request.user.is_authenticated:
        return redirect("accounts:dashboard")

    next_url = _safe_next_url(request)

    if request.method == "POST":
        form = LoginForm(request.POST)
        if form.is_valid():
            user = authenticate(
                request,
                username=form.cleaned_data["username"],
                password=form.cleaned_data["password"],
            )
            if user is None:
                messages.error(request, "用户名或密码错误，请重新输入。")
            else:
                login(request, user)  # 登录状态写入 Session
                messages.success(request, f"欢迎回来，{user.username}！")
                return redirect(next_url or settings.LOGIN_REDIRECT_URL)
    else:
        form = LoginForm()

    return render(request, "accounts/login.html", {"form": form, "next": next_url})


@require_POST
def logout_view(request):
    """退出视图：logout() 会清空当前 Session。

    Django 5 不再允许通过 GET 退出（避免浏览器预取导致误退出），
    因此这里用 @require_POST 限制，模板中必须使用 POST 表单提交。
    """

    logout(request)
    messages.success(request, "已退出登录。")
    return redirect("accounts:login")


# ---------------------------------------------------- 任务三：登录后才能访问的页面


@login_required(login_url="accounts:login")
def dashboard(request):
    """个人中心：未登录时会被重定向到 accounts:login 并带上 next 参数。"""

    managed_users = []
    if is_ops_admin(request.user):
        managed_users = User.objects.order_by("-date_joined")[:10]

    return render(request, "accounts/dashboard.html", {
        "managed_users": managed_users,
        "user_count": User.objects.count(),
    })
