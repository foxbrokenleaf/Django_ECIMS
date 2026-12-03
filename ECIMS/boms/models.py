"""BOM（物料清单）模型：保存导入的 BOM 及逐行明细。"""

from django.conf import settings
from django.db import models


class Bom(models.Model):
    """一次导入的 BOM 表。"""

    name = models.CharField("BOM 名称", max_length=200)
    description = models.TextField("说明", blank=True)
    source_name = models.CharField("源文件名", max_length=255, blank=True)
    source_format = models.CharField(
        "源文件格式", max_length=10, blank=True,
        help_text="xlsx / csv / xml",
    )
    mapping = models.JSONField(
        "XML 映射配置", default=dict, blank=True,
        help_text="XML 导入时记录字段到节点路径的映射",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="创建人",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="created_boms",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "BOM"
        verbose_name_plural = "BOM"
        ordering = ["-created_at"]

    def __str__(self):
        return self.name


class BomItem(models.Model):
    """BOM 中的一行物料。

    ``component`` 为空表示导入时没有匹配到库内元件，页面会单独提示。
    """

    bom = models.ForeignKey(
        Bom, verbose_name="BOM", on_delete=models.CASCADE, related_name="items",
    )
    component = models.ForeignKey(
        "components.Component",
        verbose_name="匹配元件",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="bom_items",
    )
    raw_name = models.CharField("BOM 元件名称", max_length=200, blank=True)
    raw_model = models.CharField("型号/料号", max_length=100, blank=True)
    manufacturer = models.CharField("制造商", max_length=100, blank=True)
    quantity = models.PositiveIntegerField("数量", default=1)
    reference = models.CharField("位号", max_length=500, blank=True)
    remark = models.TextField("备注", blank=True)

    class Meta:
        verbose_name = "BOM 明细"
        verbose_name_plural = "BOM 明细"
        ordering = ["id"]

    def __str__(self):
        return f"{self.raw_model or self.raw_name} × {self.quantity}"
