"""API 通用工具：JSON 响应、请求解析、分页与权限判断。"""

import json
from functools import wraps

from django.http import JsonResponse

DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
JSON_PARAMS = {"ensure_ascii": False}


def json_response(payload, status=200):
    return JsonResponse(payload, status=status, json_dumps_params=JSON_PARAMS)


def error_response(detail, status=400, code=None):
    payload = {"detail": detail}
    if code:
        payload["code"] = code
    response = json_response(payload, status=status)
    if status == 401:
        response["WWW-Authenticate"] = "Bearer"
    return response


def forbidden_response(detail="无权执行该操作。"):
    return error_response(detail, 403, "forbidden")


def validation_error_response(form, detail="参数校验失败。"):
    return json_response({
        "detail": detail,
        "code": "validation_error",
        "errors": form.errors.get_json_data(),
    }, status=400)


def api_methods(allowed):
    """只允许指定 HTTP 方法，不允许时返回 JSON 405。"""
    allowed = tuple(method.upper() for method in allowed)

    def decorator(view_func):
        @wraps(view_func)
        def wrapper(request, *args, **kwargs):
            if request.method not in allowed:
                response = error_response(
                    "不支持的请求方法。", 405, "method_not_allowed",
                )
                response["Allow"] = ", ".join(allowed)
                return response
            return view_func(request, *args, **kwargs)

        return wrapper

    return decorator


def parse_body(request):
    """解析 JSON / 表单 / multipart 请求体；JSON 非法时返回 None。"""
    content_type = request.content_type or ""
    if "multipart/form-data" in content_type:
        return request.POST.dict()
    if not request.body:
        return {}
    if "application/json" in content_type:
        try:
            data = json.loads(request.body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return data if isinstance(data, dict) else None
    return request.POST.dict()


def requested_page_size(request):
    try:
        size = int(request.GET.get("page_size", DEFAULT_PAGE_SIZE))
    except (TypeError, ValueError):
        size = DEFAULT_PAGE_SIZE
    return max(1, min(size, MAX_PAGE_SIZE))


def paginated(paginator, page_obj, results):
    return {
        "count": paginator.count,
        "page": page_obj.number,
        "pages": paginator.num_pages,
        "page_size": paginator.per_page,
        "results": results,
    }


def is_approver(user):
    from accounts.roles import is_approver as role_is_approver
    return bool(role_is_approver(user))
