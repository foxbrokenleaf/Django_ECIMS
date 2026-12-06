"""存放容器 Excel 导出。"""

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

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

CONTAINER_SUMMARY_COLUMNS = (
    ("序号", 6),
    ("容器名称", 20),
    ("存储格", 20),
    ("UUID", 38),
    ("元件数", 10),
    ("创建时间", 20),
)

_HEADER_FILL = PatternFill("solid", fgColor="0D6EFD")
_HEADER_FONT = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFF")
_BODY_FONT = Font(name="Microsoft YaHei", size=10)
_BORDER = Border(
    left=Side(style="thin", color="D5D9DF"),
    right=Side(style="thin", color="D5D9DF"),
    top=Side(style="thin", color="D5D9DF"),
    bottom=Side(style="thin", color="D5D9DF"),
)


def _component_row(index, component, container):
    category = component.category
    return (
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
    )


def build_storage_workbook(container, components):
    rows = [
        _component_row(index, component, container)
        for index, component in enumerate(components, start=1)
    ]
    return build_workbook(
        STORAGE_EXPORT_COLUMNS,
        rows,
        sheet_title=f"{container.name}-存放清单",
    )


def build_all_storage_workbook(containers, components):
    """所有容器汇总 + 全部已存放元件，两个工作表。"""
    rows = [
        _component_row(index, component, component.storage_container)
        for index, component in enumerate(components, start=1)
    ]
    workbook = build_workbook(
        STORAGE_EXPORT_COLUMNS,
        rows,
        sheet_title="全部存放元件",
    )
    workbook.active.title = "全部存放元件"

    summary = workbook.create_sheet("容器汇总", 0)
    for column_index, (header, min_width) in enumerate(
        CONTAINER_SUMMARY_COLUMNS, start=1,
    ):
        cell = summary.cell(row=1, column=column_index, value=header)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = _BORDER
        summary.column_dimensions[get_column_letter(column_index)].width = min_width

    summary.row_dimensions[1].height = 24
    summary.freeze_panes = "A2"
    for index, container in enumerate(containers, start=1):
        count = getattr(container, "component_count", None)
        if count is None:
            count = container.components.filter(is_active=True).count()
        values = (
            index,
            container.name,
            container.storage_grid,
            str(container.uid),
            count,
            container.created_at,
        )
        for column_index, value in enumerate(values, start=1):
            cell = summary.cell(row=index + 1, column=column_index, value=value)
            cell.font = _BODY_FONT
            cell.border = _BORDER
            if column_index == 6:
                cell.number_format = "yyyy-mm-dd hh:mm:ss"

    summary.auto_filter.ref = (
        f"A1:{get_column_letter(len(CONTAINER_SUMMARY_COLUMNS))}"
        f"{max(summary.max_row, 1)}"
    )
    return workbook


def storage_export_response(container, components):
    workbook = build_storage_workbook(container, components)
    safe_name = container.name.replace("/", "-").replace("\\", "-")
    return xlsx_response(
        workbook,
        export_filename(f"存放清单-{safe_name}"),
    )


def all_storage_export_response(containers, components):
    workbook = build_all_storage_workbook(containers, components)
    return xlsx_response(
        workbook,
        export_filename("全部存放清单"),
    )
