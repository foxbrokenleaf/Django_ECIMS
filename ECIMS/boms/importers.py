"""BOM 导入：解析 xlsx/csv、匹配库内元件并生成导入模板。"""

import csv
import io
import re
import uuid
from urllib.parse import quote

from django.db import transaction
from django.http import HttpResponse
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from components.models import Component

from .models import Bom, BomItem

MAX_BOM_ROWS = 2000
MAX_REPORTED_ERRORS = 200
BOM_TEMPLATE_FILENAME = "BOM导入模板.xlsx"
XLSX_CONTENT_TYPE = (
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
)

BOM_HEADERS = ["元件名称", "型号/料号", "制造商", "数量", "位号", "备注", "UID"]

HEADER_ALIASES = {
    "名称": "元件名称",
    "元件": "元件名称",
    "Comment": "元件名称",
    "型号": "型号/料号",
    "料号": "型号/料号",
    "PartNumber": "型号/料号",
    "Part": "型号/料号",
    "厂商": "制造商",
    "Manufacturer": "制造商",
    "Qty": "数量",
    "Quantity": "数量",
    "Designator": "位号",
    "Reference": "位号",
    "描述": "备注",
    "Description": "备注",
    "uuid": "UID",
}


class BomImportError(Exception):
    """BOM 文件无法解析或没有有效行，message 可直接展示。"""


def _text(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _normalize_header(value):
    return re.sub(r"\s+", "", str(value or "")).replace("／", "/")


def _canonical_header(value):
    header = _normalize_header(value)
    if header in BOM_HEADERS:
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
            raise BomImportError("CSV 文件请使用 UTF-8 或 GBK 编码。")
        return list(csv.reader(io.StringIO(text)))

    if not name.endswith(".xlsx"):
        raise BomImportError("仅支持 .xlsx 或 .csv 文件。")

    try:
        workbook = load_workbook(uploaded_file, read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        raise BomImportError(f"无法读取 Excel 文件：{exc}") from exc

    try:
        rows = list(workbook.active.iter_rows(values_only=True))
    finally:
        workbook.close()
    return rows


def _parse_rows(uploaded_file):
    rows = _read_rows(uploaded_file)
    if not rows:
        raise BomImportError("文件是空的。")

    headers = [_canonical_header(cell) for cell in rows[0]]
    if "型号/料号" not in headers:
        raise BomImportError("缺少表头：型号/料号")
    if "数量" not in headers:
        raise BomImportError("缺少表头：数量")
    if len(headers) != len(set(headers)):
        raise BomImportError("表头存在重复列，请检查文件。")

    data_rows = []
    for raw_row in rows[1:]:
        if all(_text(cell) == "" for cell in raw_row):
            continue
        data_rows.append(dict(zip(headers, raw_row)))

    if not data_rows:
        raise BomImportError("没有找到可导入的数据行。")
    if len(data_rows) > MAX_BOM_ROWS:
        raise BomImportError(
            f"单次最多导入 {MAX_BOM_ROWS} 行，当前文件有 {len(data_rows)} 行。"
        )
    return data_rows


def _component_indexes():
    components = list(Component.objects.filter(is_active=True))
    by_uid = {str(component.uid): component for component in components}
    by_pair = {}
    by_model = {}
    for component in components:
        by_pair[(component.model_number, component.manufacturer)] = component
        by_model.setdefault(component.model_number, []).append(component)
    return by_uid, by_pair, by_model


def _match_component(row, indexes):
    by_uid, by_pair, by_model = indexes
    uid_text = _text(row.get("UID"))
    if uid_text:
        try:
            uid = str(uuid.UUID(uid_text))
        except (AttributeError, TypeError, ValueError):
            return None, f"UID「{uid_text}」格式不正确"
        return by_uid.get(uid), (None if by_uid.get(uid) else "UID 未匹配到元件")

    model = _text(row.get("型号/料号"))
    manufacturer = _text(row.get("制造商"))
    if not model:
        return None, "型号/料号为空"

    if manufacturer:
        component = by_pair.get((model, manufacturer))
        if component is not None:
            return component, None

    candidates = by_model.get(model, [])
    if len(candidates) == 1:
        return candidates[0], None
    if len(candidates) > 1:
        return None, "同型号对应多个制造商，请填写制造商"
    return None, "库中没有匹配的元件"


def import_bom(uploaded_file, user, name, description=""):
    """解析并保存 BOM，返回 ``(bom, result)``。

    匹配不到元件的行也会保存为 ``component=None`` 的明细，方便在详情页
    看到缺口；数量非法或为 0 的行会被跳过并记录错误。
    """
    rows = _parse_rows(uploaded_file)
    indexes = _component_indexes()

    valid_items = []
    errors = []
    matched = 0
    unmatched = 0

    for row_number, row in enumerate(rows, start=2):
        quantity_text = _text(row.get("数量"))
        try:
            quantity = int(quantity_text)
            if quantity <= 0:
                raise ValueError
        except (TypeError, ValueError):
            errors.append({
                "row": row_number,
                "message": "数量必须是大于 0 的整数。",
                "model": _text(row.get("型号/料号")),
            })
            continue

        component, match_error = _match_component(row, indexes)
        if component is not None:
            matched += 1
        else:
            unmatched += 1
            if match_error:
                errors.append({
                    "row": row_number,
                    "message": match_error,
                    "model": _text(row.get("型号/料号")),
                })

        valid_items.append(BomItem(
            component=component,
            raw_name=_text(row.get("元件名称")) or (
                component.name if component else ""
            ),
            raw_model=_text(row.get("型号/料号")),
            manufacturer=_text(row.get("制造商")),
            quantity=quantity,
            reference=_text(row.get("位号")),
            remark=_text(row.get("备注")),
        ))

    if not valid_items:
        raise BomImportError("没有可导入的有效行，请检查型号和数量列。")

    with transaction.atomic():
        source_name = (getattr(uploaded_file, "name", "") or "")[:255]
        source_format = "csv" if source_name.lower().endswith(".csv") else "xlsx"
        bom = Bom.objects.create(
            name=name.strip() or "未命名 BOM",
            description=description or "",
            source_name=source_name,
            source_format=source_format,
            created_by=user,
        )
        for item in valid_items:
            item.bom = bom
        BomItem.objects.bulk_create(valid_items)

    return bom, {
        "total": len(rows),
        "valid": len(valid_items),
        "matched": matched,
        "unmatched": unmatched,
        "errors": errors[:MAX_REPORTED_ERRORS],
        "errors_truncated": len(errors) > MAX_REPORTED_ERRORS,
    }


def build_bom_template():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "BOM"
    fill = PatternFill("solid", fgColor="0D6EFD")
    font = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFF")
    border = Border(
        left=Side(style="thin", color="D5D9DF"),
        right=Side(style="thin", color="D5D9DF"),
        top=Side(style="thin", color="D5D9DF"),
        bottom=Side(style="thin", color="D5D9DF"),
    )
    for index, header in enumerate(BOM_HEADERS, start=1):
        cell = sheet.cell(row=1, column=index, value=header)
        cell.fill = fill
        cell.font = font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border
    sheet.row_dimensions[1].height = 24
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(len(BOM_HEADERS))}1"

    example = [
        "贴片电阻 10kΩ", "RC0603-10K", "Yageo", 10,
        "R1,R2,R3", "电源分压", "",
    ]
    for column, value in enumerate(example, start=1):
        sheet.cell(row=2, column=column, value=value)

    widths = [24, 18, 16, 8, 24, 24, 38]
    for index, width in enumerate(widths, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    notes = workbook.create_sheet("填写说明")
    notes_rows = [
        ("列名", "说明"),
        ("元件名称", "可选，仅用于展示。"),
        ("型号/料号", "必填，用于匹配库内元件。"),
        ("制造商", "同型号有多个制造商时必填。"),
        ("数量", "必填，正整数。"),
        ("位号", "可选，如 R1,R2,R3。"),
        ("备注", "可选。"),
        ("UID", "可选，填写后优先按 UID 匹配。"),
        ("匹配规则", "优先 UID；其次型号+制造商；最后型号唯一时自动匹配。"),
    ]
    for row_index, (first, second) in enumerate(notes_rows, start=1):
        notes.cell(row=row_index, column=1, value=first)
        notes.cell(row=row_index, column=2, value=second)
    notes.column_dimensions["A"].width = 14
    notes.column_dimensions["B"].width = 80
    return workbook


def xlsx_response(workbook, filename=BOM_TEMPLATE_FILENAME):
    buffer = io.BytesIO()
    workbook.save(buffer)
    response = HttpResponse(buffer.getvalue(), content_type=XLSX_CONTENT_TYPE)
    response["Content-Disposition"] = (
        f'attachment; filename="bom-import-template.xlsx"; '
        f"filename*=UTF-8''{quote(filename)}"
    )
    return response
