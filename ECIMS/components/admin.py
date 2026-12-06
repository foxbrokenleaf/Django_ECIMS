from django import forms
from django.contrib import admin

from .models import Category, Component, StockRecord, StorageContainer


class ComponentAdminForm(forms.ModelForm):
    """后台新增时 UID 默认留空，与网页表单保持一致（留空自动生成）。"""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.instance.pk:
            self.initial["uid"] = None
            self.fields["uid"].initial = None


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ("code", "name", "parent", "is_active", "created_at")
    list_filter = ("is_active", "parent")
    search_fields = ("name", "code")


@admin.register(StorageContainer)
class StorageContainerAdmin(admin.ModelAdmin):
    list_display = ("name", "storage_grid", "uid", "created_by", "created_at")
    search_fields = ("name", "storage_grid", "uid", "description")
    readonly_fields = ("created_at", "updated_at")


@admin.register(Component)
class ComponentAdmin(admin.ModelAdmin):
    form = ComponentAdminForm
    list_display = (
        "model_number", "name", "uid", "category", "package",
        "stock_quantity", "safety_stock", "is_low_stock", "is_active",
    )
    list_filter = ("category", "mount_type", "is_active", "manufacturer")
    search_fields = ("name", "model_number", "uid", "value", "description")
    readonly_fields = ("stock_quantity", "created_at", "updated_at")
    autocomplete_fields = ("category", "storage_container")
    fieldsets = (
        ("基本信息", {
            "fields": ("uid", "name", "model_number", "category", "manufacturer", "description")
        }),
        ("规格参数", {
            "fields": ("package", "mount_type", "value", "tolerance",
                       "voltage_rating", "power_rating", "extra_specs")
        }),
        ("库存", {
            "fields": ("stock_quantity", "safety_stock", "unit",
                       "storage_location", "storage_container", "batch_number")
        }),
        ("采购", {"fields": ("reference_price", "supplier")}),
        ("附件", {"fields": ("datasheet", "image")}),
        ("状态与审计", {
            "fields": ("is_active", "created_by", "created_at", "updated_at")
        }),
    )

    def get_readonly_fields(self, request, obj=None):
        """新增时允许手动填 UID；编辑时只读，避免改掉已被标签引用的 UID。"""
        readonly = list(self.readonly_fields)
        if obj is not None:
            readonly.append("uid")
        return readonly


@admin.register(StockRecord)
class StockRecordAdmin(admin.ModelAdmin):
    list_display = (
        "component", "record_type", "quantity",
        "quantity_after", "operator", "created_at",
    )
    list_filter = ("record_type", "created_at")
    search_fields = ("component__name", "component__model_number", "batch_number")
    readonly_fields = ("quantity_after", "created_at")