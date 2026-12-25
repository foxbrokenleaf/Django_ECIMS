"""accounts 应用表单：登录与用户创建。

表单只负责校验输入，真正的用户落库由 ``accounts.roles.create_user_with_role()``
按账户类型创建并同步 Django 后台标记。
"""

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError

from .models import UserProfile
from .updater import MAX_UPDATE_BYTES, UPDATE_SUFFIXES

User = get_user_model()


class BootstrapFormMixin:
    """给所有字段自动加上 Bootstrap 样式，保持与 components 表单风格一致。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                css = "form-check-input"
            elif isinstance(widget, forms.Select):
                css = "form-select"
            else:
                css = "form-control"
            widget.attrs["class"] = f"{widget.attrs.get('class', '')} {css}".strip()


class LoginForm(BootstrapFormMixin, forms.Form):
    """登录表单：只收集用户名与密码，认证交给 authenticate()。"""

    username = forms.CharField(
        label="用户名",
        max_length=150,
        widget=forms.TextInput(attrs={
            "autofocus": True,
            "autocomplete": "username",
            "placeholder": "请输入用户名",
        }),
    )
    password = forms.CharField(
        label="密码",
        widget=forms.PasswordInput(attrs={
            "autocomplete": "current-password",
            "placeholder": "请输入密码",
        }),
    )


class UserCreateForm(BootstrapFormMixin, forms.Form):
    """创建用户表单，可选择账户类型。"""

    username = forms.CharField(
        label="用户名",
        max_length=150,
        help_text="150 个字符以内，可使用字母、数字和 @/./+/-/_",
    )
    email = forms.EmailField(label="邮箱", required=False)
    account_type = forms.ChoiceField(
        label="账户类型",
        choices=UserProfile.Role.choices,
        initial=UserProfile.Role.NORMAL,
        help_text="普通用户：只读查询与申请；仓库管理员：业务维护与审批；运维管理员：用户与系统管理",
    )
    password1 = forms.CharField(
        label="密码",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )
    password2 = forms.CharField(
        label="确认密码",
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean_username(self):
        username = self.cleaned_data["username"].strip()
        if User.objects.filter(username__iexact=username).exists():
            raise ValidationError("该用户名已被占用，请更换一个。")
        return username

    def clean(self):
        cleaned = super().clean()
        password1 = cleaned.get("password1")
        password2 = cleaned.get("password2")

        if password1 and password2 and password1 != password2:
            self.add_error("password2", "两次输入的密码不一致。")

        if password1:
            try:
                validate_password(password1)
            except ValidationError as exc:
                self.add_error("password1", exc)
        return cleaned


class SystemUpdateForm(forms.Form):
    """上传更新包并执行系统更新。"""

    package = forms.FileField(
        label="更新包",
        help_text="支持 .zip / .tar.gz / .tgz；请使用 ECIMS clean 部署包",
    )
    install_requirements = forms.BooleanField(
        label="同时安装 requirements.txt 依赖",
        required=False,
        initial=True,
    )
    run_migrations = forms.BooleanField(
        label="更新后执行数据库迁移",
        required=False,
        initial=True,
    )
    auto_restart = forms.BooleanField(
        label="更新完成后自动重启服务（Linux + serve.py）",
        required=False,
        initial=True,
    )
    confirm = forms.BooleanField(
        label="我确认已备份数据，并了解更新只会替换程序文件，不会覆盖数据库和 media",
        required=True,
    )

    def clean_package(self):
        package = self.cleaned_data.get("package")
        name = (getattr(package, "name", "") or "").lower()
        if not name.endswith(UPDATE_SUFFIXES):
            raise ValidationError("仅支持 .zip、.tar.gz 或 .tgz 更新包。")
        if package is not None and package.size > MAX_UPDATE_BYTES:
            raise ValidationError("更新包不能超过 100MB。")
        return package
