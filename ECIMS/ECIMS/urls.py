"""
URL configuration for ECIMS project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.staticfiles.views import serve as staticfiles_serve
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.views.static import serve as media_serve

urlpatterns = [
    path(
        "",
        RedirectView.as_view(pattern_name="components:component_list", permanent=False),
        name="home",
    ),
    path("accounts/", include("accounts.urls")),
    path("components/", include("components.urls")),
    path("requisitions/", include("requisitions.urls")),
    path("labels/", include("labels.urls")),
    path("boms/", include("boms.urls")),
    path("assistant/", include("assistant.urls")),
    path("api/v1/", include("api.urls")),
    path("admin/", admin.site.urls),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
else:
    # DEBUG=False 时 runserver 不会再自动服务静态文件，导致 /admin/ 的
    # CSS/JS 404、后台显示错乱。这里补两个轻量路由，方便局域网直连；
    # 公网/正式部署建议改用 Nginx 或 WhiteNoise，并移除本段。
    urlpatterns += [
        re_path(
            r"^static/(?P<path>.*)$",
            staticfiles_serve,
            {"insecure": True},
        ),
        re_path(
            r"^media/(?P<path>.*)$",
            media_serve,
            {"document_root": settings.MEDIA_ROOT},
        ),
    ]

