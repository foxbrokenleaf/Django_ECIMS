"""首次部署引导中间件。

数据库里还没有任何用户时，自动把浏览器访问跳转到创建管理员页面；
接口请求返回 JSON 503，避免把 HTML 页面当成 API 响应返回给客户端。
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import JsonResponse
from django.shortcuts import redirect
from django.urls import reverse


class FirstRunSetupMiddleware:
    """无用户时进行首次部署引导。"""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if self._is_exempt(path):
            return self.get_response(request)

        User = get_user_model()
        if not User.objects.exists():
            if path.startswith("/api/"):
                return JsonResponse(
                    {
                        "detail": "系统尚未初始化，请先在网页端创建管理员账户。",
                        "code": "setup_required",
                    },
                    status=503,
                    json_dumps_params={"ensure_ascii": False},
                )
            return redirect("accounts:setup")

        return self.get_response(request)

    @staticmethod
    def _is_exempt(path):
        if path == reverse("accounts:setup"):
            return True
        if path.startswith(settings.STATIC_URL) or path.startswith(settings.MEDIA_URL):
            return True
        if path == "/favicon.ico":
            return True
        return False
