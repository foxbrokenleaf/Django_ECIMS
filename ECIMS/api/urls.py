"""移动端 API 路由（v1）。"""

from django.urls import path

from . import views

app_name = "api"

urlpatterns = [
    path("", views.api_root, name="root"),
    path("auth/login/", views.login, name="login"),
    path("auth/logout/", views.logout, name="logout"),
    path("auth/me/", views.me, name="me"),
    path("categories/", views.category_list, name="category_list"),
    path("components/", views.component_list, name="component_list"),
    path("components/<int:pk>/", views.component_detail, name="component_detail"),
    path(
        "components/uid/<str:uid>/",
        views.component_by_uid,
        name="component_by_uid",
    ),
    path(
        "components/<int:pk>/stock-records/",
        views.component_stock_records,
        name="component_stock_records",
    ),
    path(
        "components/<int:pk>/stock/",
        views.component_stock,
        name="component_stock",
    ),
]
