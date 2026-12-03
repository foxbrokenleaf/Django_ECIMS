"""BOM 路由。"""

from django.urls import path

from . import views

app_name = "boms"

urlpatterns = [
    path("", views.bom_list, name="bom_list"),
    path("import/", views.bom_import, name="bom_import"),
    path("import/xml/", views.bom_import_xml, name="bom_import_xml"),
    path(
        "import/template/",
        views.bom_import_template,
        name="bom_import_template",
    ),
    path("<int:pk>/", views.bom_detail, name="bom_detail"),
    path("<int:pk>/delete/", views.bom_delete, name="bom_delete"),
]
