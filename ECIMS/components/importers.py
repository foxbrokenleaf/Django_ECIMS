"""元件批量导入：解析 xlsx/csv、逐行校验并生成导入模板。"""

import csv
import io
import re
from urllib.parse import quote

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.http import HttpResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .forms import ComponentForm
from .models import Category
from .services import create_component_from_form

MAX_IMPORT_ROWS = 1000
MAX_REPORTED_ERRORS = 200
TEMPLATE_FILENAME = "元件批量导入模板.xlsx"
XLSX_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

IMPORT_HEADERS = [
    "元件名称", "型号/料号", "品类", "品类编码", "制造商", "封装", "安装方式",
    "参数值", "精度/容差", "额定电压", "额定功率", "单位", "安全库存",
    "初始库存", "存放位置", "批次号", "参考单价", "供应商", "描述",
    "扩展参数", "UID",
]

# 常见的另一种写法，导入时会自动映射到标准列名
HEADER_ALIASES = {
    "名称": "元件名称",
    "元件名": "元件名称",
    "型号": "型号/料号",
    "料号": "型号/料号",
    "型号料号": "型号/料号",
    "品类名称": "品类",
    "类别": "品类",
    "分类": "品类",
    "厂商": "制造商",
    "厂家": "制造商",
    "安装": "安装方式",
    "封装形式": "封装",
    "参数": "参数值",
    "精度": "精度/容差",
    "容差": "精度/容差",
    "库存": "初始库存",
    "当前库存": "初始库存",
    "初始数量": "初始库存",
    "单价": "参考单价",
    "备注": "描述",
    "说明": "描述",
    "扩展": "扩展参数",
    "额外参数": "扩展参数",
    "唯一标识": "UID",
    "唯一标识符id": "UID",
    "uniqueid": "UID",
    "uid": "UID",
}

MOUNT_TYPE_ALIASES = {
    "SMD": "SMD",
    "贴片": "SMD",
    "表面贴装": "SMD",
    "THT": "THT",
    "插件": "THT",
    "直插": "THT",
    "通孔": "THT",
    "OTHER": "OTHER",
    "其他": "OTHER",
}


class ImportFileError(Exception):
    """文件本身无法解析（格式/表头/行数），message 可直接展示。"""


def _text(value):
    """把单元格转成去空格字符串；Excel 的 20.0 转成 20。"""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _normalize_header(value):
    return re.sub(r"\s+", "", str(value or "")).replace("／", "/")


def _canonical_header(value):
    header = _normalize_header(value)
    if header in IMPORT_HEADERS:
        return header
    return HEADER_ALIASES.get(header) or HEADER_ALIASES.get(header.lower())


def _read_rows(uploaded_file):
    name = (getattr(uploaded_file, "name", "") or "").lower()

    if name.endswith(".csv"):
        raw = uploaded_file.read()
        for encoding in ("utf-8-sig", "gbk"):
            try:
                text = raw.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        else:
            raise ImportFileError("CSV 文件请使用 UTF-8 或 GBK 编码。")
        return list(csv.reader(io.StringIO(text)))

    if not name.endswith(".xlsx"):
        raise ImportFileError("仅支持 .xlsx 或 .csv 文件。")

    try:
        workbook = load_workbook(uploaded_file, read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 - 统一转成页面提示
        raise ImportFileError(f"无法读取 Excel 文件：{exc}") from exc

    try:
        rows = list(workbook.active.iter_rows(values_only=True))
    finally:
        workbook.close()
    return rows


def _parse_table(uploaded_file):
    rows = _read_rows(uploaded_file)
    if not rows:
        raise ImportFileError("文件是空的。")

    headers = [_canonical_header(cell) for cell in rows[0]]
    if not any(headers):
        raise ImportFileError("第一行必须是表头。")

    missing = [name for name in ("元件名称", "型号/料号") if name not in headers]
    if "品类" not in headers and "品类编码" not in headers:
        missing.append("品类（或品类编码）")
    if missing:
        raise ImportFileError("缺少表头：" + "、".join(missing))
    if len(headers) != len(set(headers)):
        raise ImportFileError("表头存在重复列，请检查文件。")

    data_rows = []
    for raw_row in rows[1:]:
        if all(_text(cell) == "" for cell in raw_row):
            continue
        data_rows.append(dict(zip(headers, raw_row)))

    if not data_rows:
        raise ImportFileError("没有找到可导入的数据行。")
    if len(data_rows) > MAX_IMPORT_ROWS:
        raise ImportFileError(
            f"单次最多导入 {MAX_IMPORT_ROWS} 行，当前文件有 {len(data_rows)} 行。"
        )
    return headers, data_rows


def _category_indexes():
    categories = list(
        Category.objects.filter(is_active=True).select_related("parent")
    )
    by_code = {category.code: category for category in categories}
    by_path = {}
    by_name = {}
    duplicate_names = set()

    for category in categories:
        by_path[category.full_path] = category
        if category.name in by_name:
            duplicate_names.add(category.name)
        else:
            by_name[category.name] = category

    for name in duplicate_names:
        by_name.pop(name, None)
    return by_code, by_path, by_name


def _resolve_category(row, indexes):
    by_code, by_path, by_name = indexes
    code = _text(row.get("品类编码"))
    if code:
        category = by_code.get(code)
        if category is None:
            return None, f"品类编码「{code}」不存在"
        return category, None

    path = _text(row.get("品类")).replace("\\", "/")
    if not path:
        return None, "品类为空，请填写品类完整路径或品类编码"

    path = "/".join(part.strip() for part in path.split("/") if part.strip())
    category = by_path.get(path)
    if category is not None:
        return category, None

    category = by_name.get(path)
    if category is not None:
        return category, None

    return None, f"品类「{path}」不存在（若名称不唯一，请填写完整路径）"


def _mount_type(value):
    text = _text(value).upper()
    if not text:
        return "SMD"
    for key, code in MOUNT_TYPE_ALIASES.items():
        if key.upper() == text:
            return code
    return text


def _row_form_data(row, category):
    return {
        "uid": _text(row.get("UID")),
        "name": _text(row.get("元件名称")),
        "model_number": _text(row.get("型号/料号")),
        "category": category.pk,
        "manufacturer": _text(row.get("制造商")),
        "description": _text(row.get("描述")),
        "package": _text(row.get("封装")),
        "mount_type": _mount_type(row.get("安装方式")),
        "value": _text(row.get("参数值")),
        "tolerance": _text(row.get("精度/容差")),
        "voltage_rating": _text(row.get("额定电压")),
        "power_rating": _text(row.get("额定功率")),
        "extra_specs": _text(row.get("扩展参数")) or "{}",
        "safety_stock": _text(row.get("安全库存")) or 0,
        "unit": _text(row.get("单位")) or "个",
        "storage_location": _text(row.get("存放位置")),
        "batch_number": _text(row.get("批次号")),
        "reference_price": _text(row.get("参考单价")) or "0.0000",
        "supplier": _text(row.get("供应商")),
        "is_active": "on",
        "initial_stock": _text(row.get("初始库存")) or 0,
    }


def _format_form_errors(form):
    parts = []
    for field, errors in form.errors.items():
        if field == "__all__":
            label = "表单"
        else:
            form_field = form.fields.get(field)
            label = form_field.label if form_field else field
        for error in errors:
            parts.append(f"{label}：{error}")
    return "；".join(parts)[:500]


def import_components(uploaded_file, user):
    """逐行导入元件，返回汇总结果。

    - 每行独立事务：成功的行落库，失败的行记录行号与原因；
    - 型号/制造商、UID 重复的行会被跳过；
    - 初始库存 > 0 时生成入库流水。
    """
    _headers, rows = _parse_table(uploaded_file)
    indexes = _category_indexes()

    created = 0
    errors = []
    for row_number, row in enumerate(rows, start=2):
        category, error = _resolve_category(row, indexes)
        if error:
            errors.append({
                "row": row_number,
                "message": error,
                "name": _text(row.get("元件名称")),
                "model_number": _text(row.get("型号/料号")),
            })
            continue

        form = ComponentForm(_row_form_data(row, category))
        if not form.is_valid():
            errors.append({
                "row": row_number,
                "message": _format_form_errors(form),
                "name": _text(row.get("元件名称")),
                "model_number": _text(row.get("型号/料号")),
            })
            continue

        try:
            create_component_from_form(form, user)
        except IntegrityError:
            errors.append({
                "row": row_number,
                "message": "UID 或「型号+制造商」与已有数据重复。",
                "name": _text(row.get("元件名称")),
                "model_number": _text(row.get("型号/料号")),
            })
            continue
        except ValidationError as exc:
            errors.append({
                "row": row_number,
                "message": "；".join(exc.messages)[:500],
                "name": _text(row.get("元件名称")),
                "model_number": _text(row.get("型号/料号")),
            })
            continue

        created += 1

    truncated = len(errors) > MAX_REPORTED_ERRORS
    return {
        "total": len(rows),
        "created": created,
        "failed": len(errors),
        "errors": errors[:MAX_REPORTED_ERRORS],
        "errors_truncated": truncated,
    }


def _style_header(sheet, headers):
    fill = PatternFill("solid", fgColor="0D6EFD")
    font = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFF")
    side = Side(style="thin", color="D5D9DF")
    border = Border(left=side, right=side, top=side, bottom=side)

    for index, header in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=index, value=header)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border
    sheet.row_dimensions[1].height = 24
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"


def build_import_template():
    """生成带示例行与填写说明的导入模板。"""
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "元件导入"
    _style_header(sheet, IMPORT_HEADERS)

    example = [
        "贴片电阻 10kΩ", "RC0603-10K", "电阻/贴片电阻", "", "Yageo", "0603",
        "贴片", "10kΩ", "1%", "50V", "0.1W", "个", 20, 100,
        "A柜-3层-05格", "B2026", "0.0100", "立创商城", "常用分压电阻",
        '{"温度系数": "±100ppm"}', "",
    ]
    for column, value in enumerate(example, start=1):
        sheet.cell(row=2, column=column, value=value)

    widths = {
        "元件名称": 24, "型号/料号": 18, "品类": 26, "品类编码": 40,
        "制造商": 16, "封装": 12, "安装方式": 12, "参数值": 16,
        "精度/容差": 12, "额定电压": 12, "额定功率": 12, "单位": 8,
        "安全库存": 10, "初始库存": 10, "存放位置": 20, "批次号": 14,
        "参考单价": 12, "供应商": 16, "描述": 30, "扩展参数": 30, "UID": 38,
    }
    for index, header in enumerate(IMPORT_HEADERS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = widths.get(
            header, 16,
        )

    notes = workbook.create_sheet("填写说明")
    notes_rows = [
        ("列名", "说明"),
        ("元件名称", "必填。"),
        ("型号/料号", "必填；同一制造商下型号不能重复。"),
        ("品类", "必填（与品类编码二选一）。填完整路径，如 电阻/贴片电阻；"
                 "名称全局唯一时也可只填名称。"),
        ("品类编码", "可选。品类编码由系统自动生成（CAT-...），一般不用填。"),
        ("安装方式", "贴片 / 插件 / 其他，或 SMD / THT / OTHER；留空默认贴片。"),
        ("扩展参数", '可选，JSON 对象，如 {"温度系数": "±100ppm"}。'),
        ("UID", "可选。留空自动生成；填写必须是唯一的标准 UUID。"),
        ("初始库存", "可选。大于 0 时会生成一条入库流水。"),
        ("重复数据", "型号+制造商重复、UID 重复的行会跳过并给出错误。"),
        ("文件格式", "仅支持 .xlsx / .csv；单次最多 1000 行。"),
    ]
    for row_index, (first, second) in enumerate(notes_rows, start=1):
        notes.cell(row=row_index, column=1, value=first)
        notes.cell(row=row_index, column=2, value=second)
    _style_header(notes, ("列名", "说明"))
    notes.column_dimensions["A"].width = 14
    notes.column_dimensions["B"].width = 80

    return workbook


def xlsx_response(workbook, filename=TEMPLATE_FILENAME):
    buffer = io.BytesIO()
    workbook.save(buffer)
    response = HttpResponse(buffer.getvalue(), content_type=XLSX_CONTENT_TYPE)
    response["Content-Disposition"] = (
        f'attachment; filename="components-import-template.xlsx"; '
        f"filename*=UTF-8''{quote(filename)}"
    )
    return response
