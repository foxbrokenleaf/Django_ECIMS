from django.urls import path

from . import storage_views, views

app_name = "components"

urlpatterns = [
    path("", views.component_list, name="component_list"),
    path("dashboard/", views.component_dashboard, name="dashboard"),
    path("stock-records/", views.stock_record_list, name="stock_record_list"),
    path("create/", views.component_create, name="component_create"),
    path("import/", views.component_import, name="component_import"),
    path(
        "import/template/",
        views.component_import_template,
        name="component_import_template",
    ),
    path(
        "import/prices/",
        views.component_price_import,
        name="component_price_import",
    ),
    path(
        "import/prices/template/",
        views.component_price_import_template,
        name="component_price_import_template",
    ),
    path("bulk-delete/", views.component_bulk_delete, name="component_bulk_delete"),
    path("<int:pk>/", views.component_detail, name="component_detail"),
    path("<int:pk>/edit/", views.component_edit, name="component_edit"),
    path("<int:pk>/delete/", views.component_delete, name="component_delete"),
    path("<int:pk>/price/", views.component_price, name="component_price"),
    path("<int:pk>/stock/", views.component_stock, name="component_stock"),
    path("categories/", views.category_list, name="category_list"),
    path("categories/search/", views.category_search, name="category_search"),
    path("categories/tree/", views.category_tree, name="category_tree"),
    path("categories/create/", views.category_create, name="category_create"),
    path(
        "categories/bulk-create/",
        views.category_bulk_create,
        name="category_bulk_create",
    ),
    path("categories/<int:pk>/", views.category_detail, name="category_detail"),
    path("categories/<int:pk>/edit/", views.category_edit, name="category_edit"),
    path("categories/<int:pk>/delete/", views.category_delete, name="category_delete"),
    path("storage/", storage_views.storage_workspace, name="storage_workspace"),
    path(
        "storage/search/",
        storage_views.storage_container_search,
        name="storage_container_search",
    ),
    path(
        "storage/assign/",
        storage_views.storage_assign,
        name="storage_assign",
    ),
    path(
        "storage/export/",
        storage_views.storage_export_all,
        name="storage_export_all",
    ),
    path(
        "storage/<int:pk>/export/",
        storage_views.storage_export,
        name="storage_export",
    ),
    path(
        "storage/containers/",
        storage_views.storage_container_list,
        name="storage_container_list",
    ),
    path(
        "storage/containers/create/",
        storage_views.storage_container_create,
        name="storage_container_create",
    ),
    path(
        "storage/containers/<int:pk>/edit/",
        storage_views.storage_container_edit,
        name="storage_container_edit",
    ),
    path(
        "storage/containers/<int:pk>/delete/",
        storage_views.storage_container_delete,
        name="storage_container_delete",
    ),
]