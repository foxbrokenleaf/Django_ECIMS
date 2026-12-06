import re
import uuid

from django.db import models
from django.db.models import Q
from django.contrib.auth import get_user_model
from django.core.validators import MinValueValidator
from decimal import Decimal

User = get_user_model()


def generate_category_code():
    """品类编码：系统生成的唯一 ID，格式 CAT-<UUID4 十六进制>。"""
    return f"CAT-{uuid.uuid4().hex.upper()}"


class Category(models.Model):
    """品类：支持多级分类，如 电阻 -> 贴片电阻 -> 0603"""
    name = models.CharField("品类名称", max_length=100)
    code = models.CharField(
        "品类编码",
        max_length=50,
        unique=True,
        editable=False,
        default=generate_category_code,
        help_text="系统自动生成的唯一 ID，创建后不可修改",
    )
    parent = models.ForeignKey(
        "self",
        verbose_name="上级品类",
        on_delete=models.CASCADE,
        null=True, blank=True,
        related_name="children",
    )
    description = models.TextField("描述", blank=True)
    is_active = models.BooleanField("启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "品类"
        verbose_name_plural = "品类"
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["parent", "name"],
                name="unique_category_name_per_parent",
            )
        ]

    def __str__(self):
        return f"{self.parent} / {self.name}" if self.parent else self.name

    def save(self, *args, **kwargs):
        """兜底：编码为空时自动补一个，保证任何入口都不会出现空编码。"""
        if not self.code:
            self.code = generate_category_code()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"code"}
        super().save(*args, **kwargs)

    @property
    def full_path(self):
        """返回完整路径，如 电阻/贴片电阻/0603"""
        names = [self.name]
        node = self.parent
        while node:
            names.append(node.name)
            node = node.parent
        return "/".join(reversed(names))


def category_subtree_ids(category_id):
    """返回品类自身及全部子孙品类的 ID，用于按品类树筛选元件。"""
    children_map = {}
    for pk, parent_id in Category.objects.values_list("pk", "parent_id"):
        children_map.setdefault(parent_id, []).append(pk)

    ids, stack = [], [category_id]
    while stack:
        current = stack.pop()
        ids.append(current)
        stack.extend(children_map.get(current, []))
    return ids


class StorageContainer(models.Model):
    """存放容器：名称、存储格与可手动设置的 UUID。"""

    uid = models.UUIDField(
        "唯一标识符ID",
        default=uuid.uuid4,
        editable=True,
        blank=True,
        unique=True,
        help_text="留空时自动生成；用于扫码或外部系统识别",
    )
    name = models.CharField("容器名称", max_length=100, unique=True)
    storage_grid = models.CharField(
        "存储格", max_length=100, blank=True,
        help_text="如 A柜-3层-05格",
    )
    description = models.TextField("描述", blank=True)
    created_by = models.ForeignKey(
        User,
        verbose_name="创建人",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="created_storage_containers",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "存放容器"
        verbose_name_plural = "存放容器"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name}（{self.storage_grid}）" if self.storage_grid else self.name

    def save(self, *args, **kwargs):
        if not self.uid:
            self.uid = uuid.uuid4()
            if kwargs.get("update_fields") is not None:
                kwargs["update_fields"] = set(kwargs["update_fields"]) | {"uid"}
        super().save(*args, **kwargs)


class Component(models.Model):
    """元件：核心实体"""

    class MountType(models.TextChoices):
        SMD = "SMD", "贴片"
        THT = "THT", "插件"
        OTHER = "OTHER", "其他"

    # 唯一标识：新增时可手动填写，留空则自动生成；创建后不再修改。
    # 标签二维码（qr_content="uid"）与扫码查询（labels:scan）都以它定位元件。
    uid = models.UUIDField(
        "唯一标识符ID",
        default=uuid.uuid4,
        editable=True,
        blank=True,
        unique=True,
        help_text="留空时自动生成；用于标签二维码与扫码查询，创建后不可修改",
    )

    # 基本信息
    name = models.CharField("元件名称", max_length=200)
    model_number = models.CharField("型号/料号", max_length=100, db_index=True)
    category = models.ForeignKey(
        Category,
        verbose_name="所属品类",
        on_delete=models.PROTECT,
        related_name="components",
    )
    manufacturer = models.CharField("制造商", max_length=100, blank=True)
    description = models.TextField("描述", blank=True)

    # 规格参数
    package = models.CharField("封装", max_length=50, blank=True, db_index=True)
    mount_type = models.CharField(
        "安装方式", max_length=10, choices=MountType.choices, default=MountType.SMD
    )
    value = models.CharField(
        "参数值", max_length=100, blank=True,
        help_text="如 10kΩ、100nF、STM32F103C8T6",
    )
    tolerance = models.CharField("精度/容差", max_length=50, blank=True)
    voltage_rating = models.CharField("额定电压", max_length=50, blank=True)
    power_rating = models.CharField("额定功率", max_length=50, blank=True)
    extra_specs = models.JSONField(
        "扩展参数", default=dict, blank=True,
        help_text="存放灵活参数，如 {'温度系数': '±100ppm'}"
    )

    # 库存相关（冗余字段，便于快速查询，实际以 StockRecord 为准）
    stock_quantity = models.IntegerField(
        "当前库存", default=0, validators=[MinValueValidator(0)]
    )
    safety_stock = models.IntegerField(
        "安全库存", default=0, validators=[MinValueValidator(0)]
    )
    unit = models.CharField("单位", max_length=20, default="个")

    # 位置与批次
    storage_location = models.CharField(
        "存放位置", max_length=100, blank=True,
        help_text="如 A柜-3层-05格"
    )
    storage_container = models.ForeignKey(
        StorageContainer,
        verbose_name="存放容器",
        on_delete=models.SET_NULL,
        null=True, blank=True,
        related_name="components",
        help_text="在存放管理页中分配",
    )
    batch_number = models.CharField("批次号", max_length=100, blank=True)

    # 采购相关
    reference_price = models.DecimalField(
        "参考单价", max_digits=12, decimal_places=4,
        default=Decimal("0.0000"),
    )
    supplier = models.CharField("供应商", max_length=100, blank=True)

    # 附件与状态
    datasheet = models.FileField(
        "数据手册", upload_to="datasheets/%Y/%m/", null=True, blank=True
    )
    image = models.ImageField(
        "图片", upload_to="components/%Y/%m/", null=True, blank=True
    )
    is_active = models.BooleanField("启用", default=True)

    # 审计
    created_by = models.ForeignKey(
        User, verbose_name="创建人", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="created_components",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "元件"
        verbose_name_plural = "元件"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["category", "is_active"]),
            models.Index(fields=["model_number"]),
            models.Index(fields=["package"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["model_number", "manufacturer"],
                name="unique_component_model_manufacturer",
            )
        ]

    def __str__(self):
        return f"{self.name} ({self.model_number})"

    def save(self, *args, **kwargs):
        """兜底：任何入口（表单、admin、脚本导入）留空 UID 都自动分配。"""
        if not self.uid:
            self.uid = uuid.uuid4()
        super().save(*args, **kwargs)

    @property
    def is_low_stock(self):
        return self.stock_quantity <= self.safety_stock


def component_keyword_q(keyword, extra_fields=()):
    """元件关键词查询条件：空格分隔多个词时按逻辑与组合。

    每个词在常用字段中模糊匹配（OR），多个词之间用 AND，例如
    ``"电阻 0603"`` 要求同时命中“电阻”和“0603”。合法 UUID 按精确匹配。
    ``extra_fields`` 供调用方追加额外的模糊匹配字段，例如标签打印页还会
    按存放位置、批次号搜索。
    """
    terms = [term for term in re.split(r"\s+", str(keyword or "").strip()) if term]
    if not terms:
        return Q()

    query = Q()
    for term in terms:
        term_query = (
            Q(name__icontains=term)
            | Q(model_number__icontains=term)
            | Q(value__icontains=term)
            | Q(manufacturer__icontains=term)
            | Q(package__icontains=term)
        )
        for field in extra_fields:
            term_query |= Q(**{f"{field}__icontains": term})

        try:
            uid = uuid.UUID(term)
        except (AttributeError, TypeError, ValueError):
            pass
        else:
            term_query |= Q(uid=uid)
        query &= term_query
    return query


class StockRecord(models.Model):
    """出入库流水：所有库存变动的唯一真实来源"""

    class RecordType(models.TextChoices):
        IN = "IN", "入库"
        OUT = "OUT", "出库"
        ADJUST = "ADJUST", "盘点调整"
        RETURN = "RETURN", "退料"

    component = models.ForeignKey(
        Component,
        verbose_name="元件",
        on_delete=models.CASCADE,
        related_name="stock_records",
    )
    record_type = models.CharField(
        "类型", max_length=10, choices=RecordType.choices
    )
    quantity = models.IntegerField(
        "数量", help_text="入库为正，出库为负"
    )
    quantity_after = models.IntegerField("变动后库存")
    unit_price = models.DecimalField(
        "单价", max_digits=12, decimal_places=4,
        default=Decimal("0.0000"),
    )
    batch_number = models.CharField("批次号", max_length=100, blank=True)
    storage_location = models.CharField("存放位置", max_length=100, blank=True)

    # 关联来源（申请单、采购单等，用字符串避免循环导入）
    source_type = models.CharField("来源类型", max_length=50, blank=True)
    source_id = models.PositiveIntegerField("来源ID", null=True, blank=True)

    remark = models.TextField("备注", blank=True)
    operator = models.ForeignKey(
        User, verbose_name="操作人", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="stock_records",
    )
    created_at = models.DateTimeField("操作时间", auto_now_add=True)

    class Meta:
        verbose_name = "出入库流水"
        verbose_name_plural = "出入库流水"
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["component", "-created_at"]),
            models.Index(fields=["record_type"]),
            models.Index(fields=["source_type", "source_id"]),
        ]

    def __str__(self):
        sign = "+" if self.quantity >= 0 else ""
        return f"{self.component} {sign}{self.quantity}"