"""BOM 后台。"""

from django.contrib import admin

from .models import Bom, BomItem


class BomItemInline(admin.TabularInline):
    model = BomItem
    extra = 0
    autocomplete_fields = ("component",)


@admin.register(Bom)
class BomAdmin(admin.ModelAdmin):
    list_display = ("name", "created_by", "created_at", "updated_at")
    search_fields = ("name", "description", "source_name")
    readonly_fields = ("created_at", "updated_at")
    inlines = (BomItemInline,)


@admin.register(BomItem)
class BomItemAdmin(admin.ModelAdmin):
    list_display = (
        "bom", "raw_model", "component", "quantity", "manufacturer",
    )
    list_filter = ("bom",)
    search_fields = ("raw_model", "raw_name", "component__model_number")
    autocomplete_fields = ("component",)
