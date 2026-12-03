"""移动端 API 路由（v1）。"""

from django.urls import path

from . import (
    ai_views,
    bom_views,
    component_views,
    label_views,
    requisition_views,
    views,
)

app_name = "api"

urlpatterns = [
    path("", views.api_root, name="root"),
    # 认证
    path("auth/login/", views.login, name="login"),
    path("auth/logout/", views.logout, name="logout"),
    path("auth/me/", views.me, name="me"),
    # 用户 / 概览
    path("dashboard/", views.dashboard, name="dashboard"),
    path("users/", views.user_list, name="user_list"),
    path("users/superuser/", views.superuser_create, name="superuser_create"),
    # 品类
    path("categories/", component_views.category_list, name="category_list"),
    path(
        "categories/create/",
        component_views.category_create,
        name="category_create",
    ),
    path(
        "categories/bulk-create/",
        component_views.category_bulk_create,
        name="category_bulk_create",
    ),
    path(
        "categories/<int:pk>/",
        component_views.category_detail,
        name="category_detail",
    ),
    path(
        "categories/<int:pk>/edit/",
        component_views.category_edit,
        name="category_edit",
    ),
    path(
        "categories/<int:pk>/delete/",
        component_views.category_delete,
        name="category_delete",
    ),
    # 元件
    path("components/", component_views.component_list, name="component_list"),
    path(
        "components/create/",
        component_views.component_create,
        name="component_create",
    ),
    path(
        "components/import/",
        component_views.component_import,
        name="component_import",
    ),
    path(
        "components/import/template/",
        component_views.component_import_template,
        name="component_import_template",
    ),
    path(
        "components/bulk-delete/",
        component_views.component_bulk_delete,
        name="component_bulk_delete",
    ),
    path(
        "components/<int:pk>/",
        component_views.component_detail,
        name="component_detail",
    ),
    path(
        "components/<int:pk>/edit/",
        component_views.component_edit,
        name="component_edit",
    ),
    path(
        "components/<int:pk>/delete/",
        component_views.component_delete,
        name="component_delete",
    ),
    path(
        "components/uid/<str:uid>/",
        component_views.component_by_uid,
        name="component_by_uid",
    ),
    path(
        "components/<int:pk>/stock-records/",
        component_views.component_stock_records,
        name="component_stock_records",
    ),
    path(
        "components/<int:pk>/stock/",
        component_views.component_stock,
        name="component_stock",
    ),
    path(
        "components/<int:pk>/label-preview/",
        label_views.label_preview,
        name="label_preview",
    ),
    # 申请单
    path(
        "requisitions/<str:kind>/",
        requisition_views.apply_list,
        name="requisition_list",
    ),
    path(
        "requisitions/<str:kind>/<int:pk>/",
        requisition_views.apply_detail,
        name="requisition_detail",
    ),
    path(
        "requisitions/<str:kind>/<int:pk>/cancel/",
        requisition_views.apply_cancel,
        name="requisition_cancel",
    ),
    path(
        "requisitions/<str:kind>/<int:pk>/review/",
        requisition_views.apply_review,
        name="requisition_review",
    ),
    # 标签
    path("labels/printers/", label_views.printer_list, name="label_printers"),
    path("labels/print/", label_views.label_print, name="label_print"),
    path("labels/history/", label_views.label_history, name="label_history"),
    path(
        "labels/history/export/",
        label_views.label_export_history,
        name="label_export_history",
    ),
    path(
        "labels/export/components/",
        label_views.label_export_components,
        name="label_export_components",
    ),
    path(
        "labels/templates/",
        label_views.template_list,
        name="label_template_list",
    ),
    path(
        "labels/templates/create/",
        label_views.template_create,
        name="label_template_create",
    ),
    path(
        "labels/templates/<int:pk>/",
        label_views.template_detail,
        name="label_template_detail",
    ),
    path(
        "labels/templates/<int:pk>/edit/",
        label_views.template_edit,
        name="label_template_edit",
    ),
    path(
        "labels/templates/<int:pk>/toggle/",
        label_views.template_toggle,
        name="label_template_toggle",
    ),
    # BOM
    path("boms/", bom_views.bom_list, name="bom_list"),
    path("boms/import/", bom_views.bom_import, name="bom_import"),
    path(
        "boms/import/xml/preview/",
        bom_views.bom_import_xml_preview,
        name="bom_import_xml_preview",
    ),
    path(
        "boms/import/xml/",
        bom_views.bom_import_xml,
        name="bom_import_xml",
    ),
    path(
        "boms/import/template/",
        bom_views.bom_import_template,
        name="bom_import_template",
    ),
    path("boms/<int:pk>/", bom_views.bom_detail, name="bom_detail"),
    path("boms/<int:pk>/delete/", bom_views.bom_delete, name="bom_delete"),
    # AI
    path("ai/chat/", ai_views.ai_chat, name="ai_chat"),
    path("ai/config/", ai_views.ai_config, name="ai_config"),
]
