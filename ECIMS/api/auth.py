"""API 认证：解析 ``Authorization: Bearer <token>`` 并校验令牌。"""

from functools import wraps

from django.http import JsonResponse
from django.utils import timezone

from .models import ApiToken

UNAUTHORIZED_MESSAGE = "未登录或令牌无效，请重新登录。"


def get_request_token(request):
    """从请求头解析并校验令牌，失败返回 None。"""
    header = request.headers.get("Authorization", "")
    if not header:
        return None

    scheme, _, raw_key = header.partition(" ")
    if scheme.lower() not in ("bearer", "token"):
        return None
    raw_key = raw_key.strip()
    if not raw_key:
        return None

    token = (
        ApiToken.objects.select_related("user")
        .filter(key_hash=ApiToken.hash_key(raw_key))
        .first()
    )
    if token is None or token.is_expired or not token.user.is_active:
        return None
    return token


def api_auth_required(view_func):
    """装饰器：校验令牌，并把 ``request.user`` 切成令牌所属用户。"""

    @wraps(view_func)
    def wrapper(request, *args, **kwargs):
        token = get_request_token(request)
        if token is None:
            response = JsonResponse(
                {"detail": UNAUTHORIZED_MESSAGE, "code": "unauthorized"},
                status=401,
                json_dumps_params={"ensure_ascii": False},
            )
            response["WWW-Authenticate"] = "Bearer"
            return response

        request.api_token = token
        request.user = token.user
        ApiToken.objects.filter(pk=token.pk).update(last_used_at=timezone.now())
        return view_func(request, *args, **kwargs)

    return wrapper
