"""存放容器 Excel 导出。"""

from labels.exports import build_workbook, export_filename, xlsx_response

STORAGE_EXPORT_COLUMNS = (
    ("序号", 6),
    ("存放容器", 18),
    ("存储格", 18),
    ("元件名称", 24),
    ("型号/料号", 18),
    ("品类", 24),
    ("末端品类名", 18),
    ("描述", 30),
    ("封装", 12),
    ("当前库存", 10),
    ("安全库存", 10),
    ("单位", 8),
    ("存放位置", 20),
    ("更新时间", 20),
    ("元件UID", 38),
)


def build_storage_workbook(container, components):
    rows = []
    for index, component in enumerate(components, start=1):
        category = component.category
        rows.append((
            index,
            container.name,
            container.storage_grid,
            component.name,
            component.model_number,
            category.full_path if category else "",
            category.name if category else "",
            component.description,
            component.package,
            component.stock_quantity,
            component.safety_stock,
            component.unit,
            component.storage_location,
            component.updated_at,
            str(component.uid),
        ))
    return build_workbook(
        STORAGE_EXPORT_COLUMNS,
        rows,
        sheet_title=f"{container.name}-存放清单",
    )


def storage_export_response(container, components):
    workbook = build_storage_workbook(container, components)
    safe_name = container.name.replace("/", "-").replace("\\", "-")
    return xlsx_response(
        workbook,
        export_filename(f"存放清单-{safe_name}"),
    )
