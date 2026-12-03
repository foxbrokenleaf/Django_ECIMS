import uuid

import components.models
from django.db import migrations, models


def regenerate_category_codes(apps, schema_editor):
    """把历史品类编码全部替换为系统生成的唯一 ID。"""
    Category = apps.get_model("components", "Category")
    used = set(Category.objects.values_list("code", flat=True))

    for category in Category.objects.all().order_by("pk").iterator():
        code = f"CAT-{uuid.uuid4().hex.upper()}"
        while code in used:
            code = f"CAT-{uuid.uuid4().hex.upper()}"
        used.add(code)
        category.code = code
        category.save(update_fields=["code"])


class Migration(migrations.Migration):

    dependencies = [
        ("components", "0003_alter_component_uid"),
    ]

    operations = [
        migrations.AlterModelOptions(
            name="category",
            options={
                "ordering": ["name"],
                "verbose_name": "品类",
                "verbose_name_plural": "品类",
            },
        ),
        migrations.AlterField(
            model_name="category",
            name="code",
            field=models.CharField(
                default=components.models.generate_category_code,
                editable=False,
                help_text="系统自动生成的唯一 ID，创建后不可修改",
                max_length=50,
                unique=True,
                verbose_name="品类编码",
            ),
        ),
        migrations.RunPython(
            regenerate_category_codes,
            migrations.RunPython.noop,
        ),
    ]
