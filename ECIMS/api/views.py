"""API：认证、用户与接口索引。"""

from django.contrib.auth import authenticate, get_user_model
from django.core.paginator import Paginator
from django.views.decorators.csrf import csrf_exempt

from accounts.forms import UserCreateForm
from accounts.roles import Role, create_user_with_role, is_ops_admin

from .auth import api_auth_required
from .models import ApiToken
from .serializers import user_payload
from .utils import (
    api_methods,
    error_response,
    forbidden_response,
    json_response,
    paginated,
    parse_body,
    requested_page_size,
    validation_error_response,
)

User = get_user_model()


# ------------------------------------------------------------------ 接口索引


@csrf_exempt
@api_methods(["GET"])
def api_root(request):
    """接口索引，方便移动端开发者快速查看入口。"""
    return json_response({
        "version": "v1",
        "authentication": {
            "login": "/api/v1/auth/login/",
            "logout": "/api/v1/auth/logout/",
            "me": "/api/v1/auth/me/",
            "header": "Authorization: Bearer <token>",
        },
        "endpoints": {
            "dashboard": "/api/v1/dashboard/",
            "users": "/api/v1/users/",
            "superusers": "/api/v1/users/superuser/",
            "categories": "/api/v1/categories/",
            "category_create": "/api/v1/categories/create/",
            "category_bulk_create": "/api/v1/categories/bulk-create/",
            "category_detail": "/api/v1/categories/{id}/",
            "category_edit": "/api/v1/categories/{id}/edit/",
            "category_delete": "/api/v1/categories/{id}/delete/",
            "components": "/api/v1/components/",
            "component_create": "/api/v1/components/create/",
            "component_import": "/api/v1/components/import/",
            "component_import_template": "/api/v1/components/import/template/",
            "component_bulk_delete": "/api/v1/components/bulk-delete/",
            "component_detail": "/api/v1/components/{id}/",
            "component_edit": "/api/v1/components/{id}/edit/",
            "component_delete": "/api/v1/components/{id}/delete/",
            "component_by_uid": "/api/v1/components/uid/{uid}/",
            "component_stock_records": "/api/v1/components/{id}/stock-records/",
            "component_stock": "/api/v1/components/{id}/stock/",
            "requisitions": "/api/v1/requisitions/{kind}/",
            "requisition_detail": "/api/v1/requisitions/{kind}/{id}/",
            "requisition_cancel": "/api/v1/requisitions/{kind}/{id}/cancel/",
            "requisition_review": "/api/v1/requisitions/{kind}/{id}/review/",
            "label_export_components": "/api/v1/labels/export/components/",
            "boms": "/api/v1/boms/",
            "bom_import": "/api/v1/boms/import/",
            "bom_import_xml_preview": "/api/v1/boms/import/xml/preview/",
            "bom_import_xml": "/api/v1/boms/import/xml/",
            "bom_import_template": "/api/v1/boms/import/template/",
            "bom_detail": "/api/v1/boms/{id}/",
            "ai_chat": "/api/v1/ai/chat/",
            "ai_config": "/api/v1/ai/config/",
        },
    })


# ------------------------------------------------------------------ 认证


@csrf_exempt
@api_methods(["POST"])
def login(request):
    """使用用户名/密码换取访问令牌。"""
    data = parse_body(request)
    if data is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return error_response("请填写用户名和密码。", 400, "missing_credentials")

    user = authenticate(request, username=username, password=password)
    if user is None:
        # 密码错误与账号停用统一返回 401，避免暴露账号是否存在
        return error_response("用户名或密码错误。", 401, "invalid_credentials")

    token, raw_key = ApiToken.issue(user)
    return json_response({
        "token": raw_key,
        "token_type": "Bearer",
        "expires_at": (
            token.expires_at.isoformat(timespec="seconds")
            if token.expires_at else None
        ),
        "user": user_payload(user),
    })


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def logout(request):
    """退出登录：吊销当前令牌。"""
    request.api_token.delete()
    return json_response({"detail": "已退出登录。"})


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def me(request):
    """当前登录用户信息。"""
    return json_response(user_payload(request.user))


# ------------------------------------------------------------------ 用户


@csrf_exempt
@api_methods(["GET", "POST"])
@api_auth_required
def user_list(request):
    """用户列表（运维管理员）；POST 创建账号。"""
    if not is_ops_admin(request.user):
        return forbidden_response("只有运维管理员可以查看或创建用户。")

    if request.method == "POST":
        return _create_user(request)

    qs = User.objects.order_by("-date_joined")
    paginator = Paginator(qs, requested_page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return json_response(paginated(
        paginator, page_obj, [user_payload(user) for user in page_obj],
    ))


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def superuser_create(request):
    """创建运维管理员（仅运维管理员）。"""
    if not is_ops_admin(request.user):
        return forbidden_response("只有运维管理员可以创建运维管理员。")
    return _create_user(request, role=Role.OPS)


def _create_user(request, role=None):
    data = parse_body(request)
    if data is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    password = data.get("password1") or data.get("password") or ""
    form = UserCreateForm({
        "username": data.get("username", ""),
        "email": data.get("email", ""),
        "account_type": role or data.get("account_type") or data.get("role") or Role.NORMAL,
        "password1": password,
        "password2": data.get("password2") or data.get("password_confirm") or password,
    })
    if not form.is_valid():
        return validation_error_response(form)

    cleaned = form.cleaned_data
    user = create_user_with_role(
        username=cleaned["username"],
        email=cleaned["email"],
        password=cleaned["password1"],
        role=cleaned["account_type"],
    )
    return json_response(user_payload(user), status=201)


@csrf_exempt
@api_methods(["GET"])
@api_auth_required
def dashboard(request):
    """个人中心概览：用户数；运维管理员额外返回最近用户（与网页一致）。"""
    managed_users = []
    if is_ops_admin(request.user):
        managed_users = [
            user_payload(user)
            for user in User.objects.order_by("-date_joined")[:10]
        ]
    return json_response({
        "user_count": User.objects.count(),
        "managed_users": managed_users,
    })
