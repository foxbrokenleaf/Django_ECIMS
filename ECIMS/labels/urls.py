"""labels 应用路由：元件标签导出与扫码查询。"""

from django.urls import path

from . import views

app_name = "labels"

urlpatterns = [
    path("", views.home, name="home"),
    path("list/", views.label_list, name="list"),
    path("list/add/", views.label_list_add, name="list_add"),
    path("list/remove/", views.label_list_remove, name="list_remove"),
    path("list/clear/", views.label_list_clear, name="list_clear"),
    path("export/components/", views.export_components, name="export_components"),
    path("scan/<uuid:uid>/", views.scan_component, name="scan"),
]
