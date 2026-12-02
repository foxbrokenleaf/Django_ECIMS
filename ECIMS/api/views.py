"""移动端 / 第三方客户端使用的 JSON API（v1）。

认证：先调用 ``POST /api/v1/auth/login/`` 换取 token，之后所有请求在
请求头携带 ``Authorization: Bearer <token>``。列表接口统一返回
``{count, page, pages, page_size, results}`` 结构。
"""

import json
import uuid
from functools import wraps

from django.contrib.auth import authenticate
from django.core.paginator import Paginator
from django.db.models import F
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt

from components.forms import StockAdjustForm
from components.models import (
    Category,
    Component,
    category_subtree_ids,
    component_keyword_q,
)
from components.services import InsufficientStock, register_stock_movement

from .auth import api_auth_required
from .models import ApiToken
from .serializers import (
    category_payload,
    component_payload,
    stock_record_payload,
    user_payload,
)

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
JSON_PARAMS = {"ensure_ascii": False}


# ------------------------------------------------------------------ 基础工具


def _json(payload, status=200):
    return JsonResponse(payload, status=status, json_dumps_params=JSON_PARAMS)


def _error(detail, status=400, code=None):
    payload = {"detail": detail}
    if code:
        payload["code"] = code
    response = _json(payload, status=status)
    if status == 401:
        response["WWW-Authenticate"] = "Bearer"
    return response


def _api_methods(allowed):
    """只允许指定 HTTP 方法，不允许时返回 JSON 405。"""
    allowed = tuple(method.upper() for method in allowed)

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if request.method not in allowed:
                response = _error("不支持的请求方法。", 405, "method_not_allowed")
                response["Allow"] = ", ".join(allowed)
                return response
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


def _parse_body(request):
    """解析 JSON 或表单请求体；JSON 非法时返回 None。"""
    if not request.body:
        return {}
    if "application/json" in (request.content_type or ""):
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None
    return request.POST.dict()


def _page_size(request):
    try:
        size = int(request.GET.get("page_size", DEFAULT_PAGE_SIZE))
    except (TypeError, ValueError):
        size = DEFAULT_PAGE_SIZE
    return max(1, min(size, MAX_PAGE_SIZE))


def _paginated(paginator, page_obj, results):
    return {
        "count": paginator.count,
        "page": page_obj.number,
        "pages": paginator.num_pages,
        "page_size": paginator.per_page,
        "results": results,
    }


def _get_component(pk):
    return (
        Component.objects.select_related("category", "created_by")
        .filter(pk=pk)
        .first()
    )


# ------------------------------------------------------------------ 接口索引


@csrf_exempt
@_api_methods(["GET"])
def api_root(request):
    """接口索引，方便移动端开发者快速查看入口。"""
    return _json({
        "version": "v1",
        "authentication": {
            "login": "/api/v1/auth/login/",
            "logout": "/api/v1/auth/logout/",
            "me": "/api/v1/auth/me/",
            "header": "Authorization: Bearer <token>",
        },
        "endpoints": {
            "categories": "/api/v1/categories/",
            "components": "/api/v1/components/",
            "component_detail": "/api/v1/components/{id}/",
            "component_by_uid": "/api/v1/components/uid/{uid}/",
            "component_stock_records": "/api/v1/components/{id}/stock-records/",
            "component_stock": "/api/v1/components/{id}/stock/",
        },
    })


# ------------------------------------------------------------------ 认证


@csrf_exempt
@_api_methods(["POST"])
def login(request):
    """使用用户名/密码换取访问令牌。"""
    data = _parse_body(request)
    if data is None:
        return _error("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    username = (data.get("username") or "").strip()
    password = data.get("password") or ""
    if not username or not password:
        return _error("请填写用户名和密码。", 400, "missing_credentials")

    user = authenticate(request, username=username, password=password)
    if user is None:
        # 密码错误与账号停用统一返回 401，避免暴露账号是否存在
        return _error("用户名或密码错误。", 401, "invalid_credentials")

    token, raw_key = ApiToken.issue(user)
    return _json({
        "token": raw_key,
        "token_type": "Bearer",
        "expires_at": (
            token.expires_at.isoformat(timespec="seconds")
            if token.expires_at else None
        ),
        "user": user_payload(user),
    })


@csrf_exempt
@_api_methods(["POST"])
@api_auth_required
def logout(request):
    """退出登录：吊销当前令牌。"""
    request.api_token.delete()
    return _json({"detail": "已退出登录。"})


@csrf_exempt
@_api_methods(["GET"])
@api_auth_required
def me(request):
    """当前登录用户信息。"""
    return _json(user_payload(request.user))


# ------------------------------------------------------------------ 品类


@csrf_exempt
@_api_methods(["GET"])
@api_auth_required
def category_list(request):
    """启用中的品类列表（扁平结构，含 parent_id 与 full_path）。"""
    qs = Category.objects.filter(is_active=True)
    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(name__icontains=keyword)

    results = [category_payload(category) for category in qs]
    return _json({"count": len(results), "results": results})


# ------------------------------------------------------------------ 元件


@csrf_exempt
@_api_methods(["GET"])
@api_auth_required
def component_list(request):
    """元件列表：支持关键词（含 UUID）、品类树、安装方式、低库存筛选。"""
    qs = Component.objects.select_related(
        "category", "category__parent", "category__parent__parent",
    ).filter(is_active=True)

    keyword = (request.GET.get("q") or "").strip()
    if keyword:
        qs = qs.filter(component_keyword_q(keyword))

    category_id = (request.GET.get("category") or "").strip()
    if category_id.isdigit():
        qs = qs.filter(category_id__in=category_subtree_ids(int(category_id)))

    mount_type = (request.GET.get("mount_type") or "").strip()
    if mount_type in Component.MountType.values:
        qs = qs.filter(mount_type=mount_type)

    if request.GET.get("low_stock") == "1":
        qs = qs.filter(stock_quantity__lte=F("safety_stock"))

    paginator = Paginator(qs, _page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return _json(_paginated(
        paginator,
        page_obj,
        [component_payload(item, request=request) for item in page_obj],
    ))


@csrf_exempt
@_api_methods(["GET"])
@api_auth_required
def component_detail(request, pk):
    """元件详情：包含最近 20 条库存流水。"""
    component = _get_component(pk)
    if component is None:
        return _error("元件不存在。", 404, "not_found")
    return _json(component_payload(
        component, request=request, include_records=True,
    ))


@csrf_exempt
@_api_methods(["GET"])
@api_auth_required
def component_by_uid(request, uid):
    """按 UUID 查询元件，供手机扫标签二维码后直接调用。"""
    try:
        uid = uuid.UUID(uid)
    except (AttributeError, TypeError, ValueError):
        return _error("UID 格式不正确，应为标准 UUID。", 400, "invalid_uid")

    component = (
        Component.objects.select_related("category", "created_by")
        .filter(uid=uid)
        .first()
    )
    if component is None:
        return _error("元件不存在。", 404, "not_found")
    return _json(component_payload(
        component, request=request, include_records=True,
    ))


@csrf_exempt
@_api_methods(["GET"])
@api_auth_required
def component_stock_records(request, pk):
    """元件库存流水，分页返回。"""
    component = _get_component(pk)
    if component is None:
        return _error("元件不存在。", 404, "not_found")

    qs = component.stock_records.select_related("operator")
    paginator = Paginator(qs, _page_size(request))
    page_obj = paginator.get_page(request.GET.get("page"))
    return _json(_paginated(
        paginator, page_obj,
        [stock_record_payload(record) for record in page_obj],
    ))


@csrf_exempt
@_api_methods(["POST"])
@api_auth_required
def component_stock(request, pk):
    """登记一笔出入库/盘点流水（与网页端规则一致）。"""
    component = _get_component(pk)
    if component is None:
        return _error("元件不存在。", 404, "not_found")

    data = _parse_body(request)
    if data is None:
        return _error("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    form = StockAdjustForm(data=data, component=component)
    if not form.is_valid():
        return _json({
            "detail": "参数校验失败。",
            "code": "validation_error",
            "errors": form.errors.get_json_data(),
        }, status=400)

    try:
        record, locked = register_stock_movement(
            component,
            record_type=form.cleaned_data["record_type"],
            signed_quantity=form.signed_quantity(),
            unit_price=form.cleaned_data.get("unit_price") or 0,
            batch_number=form.cleaned_data.get("batch_number", ""),
            storage_location=form.cleaned_data.get("storage_location", ""),
            remark=form.cleaned_data.get("remark", ""),
            operator=request.user,
        )
    except InsufficientStock as exc:
        return _json({
            "detail": str(exc),
            "code": "insufficient_stock",
            "stock_quantity": exc.component.stock_quantity,
            "delta": exc.delta,
        }, status=400)

    return _json({
        "detail": "库存变动已登记。",
        "component": component_payload(locked, request=request),
        "record": stock_record_payload(record),
    }, status=201)
