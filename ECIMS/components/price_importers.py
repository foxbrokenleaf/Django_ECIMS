"""按元件 UID 导入参考单价。"""

import re
from decimal import Decimal, InvalidOperation
from urllib.parse import quote
from uuid import UUID

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .importers import (
    MAX_IMPORT_ROWS,
    MAX_REPORTED_ERRORS,
    ImportFileError,
    XLSX_CONTENT_TYPE,
    _read_rows,
    _text,
)
from .models import Component

PRICE_HEADERS = ["元件UID", "参考单价"]
PRICE_TEMPLATE_FILENAME = "元件单价导入模板.xlsx"
MAX_PRICE = Decimal("100000000")

HEADER_ALIASES = {
    "UID": "元件UID",
    "uid": "元件UID",
    "元件uid": "元件UID",
    "uuid": "元件UID",
    "唯一标识": "元件UID",
    "唯一标识符id": "元件UID",
    "单价": "参考单价",
    "价格": "参考单价",
    "参考价格": "参考单价",
}


def _canonical_header(value):
    header = re.sub(r"\s+", "", str(value or "")).replace("／", "/")
    if header in PRICE_HEADERS:
        return header
    return HEADER_ALIASES.get(header) or HEADER_ALIASES.get(header.lower())


def _parse_table(uploaded_file):
    rows = _read_rows(uploaded_file)
    if not rows:
        raise ImportFileError("文件是空的。")

    headers = [_canonical_header(cell) for cell in rows[0]]
    missing = [name for name in PRICE_HEADERS if name not in headers]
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
    return data_rows


def _parse_price(value):
    try:
        price = Decimal(_text(value))
        if price < 0 or price >= MAX_PRICE:
            raise InvalidOperation
        return price.quantize(Decimal("0.0001"))
    except (InvalidOperation, ValueError):
        raise ValueError("参考单价必须是 0 到 99999999.9999 之间的数字。")


def import_reference_prices(uploaded_file):
    """按 UID 更新已有元件的参考单价，返回汇总。"""
    rows = _parse_table(uploaded_file)
    updated = 0
    errors = []
    seen_uids = set()

    for row_number, row in enumerate(rows, start=2):
        uid_text = _text(row.get("元件UID"))
        if not uid_text:
            errors.append({
                "row": row_number,
                "uid": "",
                "message": "UID 为空。",
            })
            continue

        try:
            uid = UUID(uid_text)
        except (AttributeError, TypeError, ValueError):
            errors.append({
                "row": row_number,
                "uid": uid_text,
                "message": "UID 格式不正确。",
            })
            continue
        if uid in seen_uids:
            errors.append({
                "row": row_number,
                "uid": uid_text,
                "message": "UID 在文件中重复，已跳过。",
            })
            continue
        seen_uids.add(uid)

        try:
            price = _parse_price(row.get("参考单价"))
        except ValueError as exc:
            errors.append({
                "row": row_number,
                "uid": uid_text,
                "message": str(exc),
            })
            continue

        component = Component.objects.filter(uid=uid).first()
        if component is None:
            errors.append({
                "row": row_number,
                "uid": uid_text,
                "message": "没有找到该 UID 对应的元件。",
            })
            continue

        component.reference_price = price
        component.save(update_fields=["reference_price", "updated_at"])
        updated += 1

    truncated = len(errors) > MAX_REPORTED_ERRORS
    return {
        "total": len(rows),
        "updated": updated,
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


def build_price_template():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "参考单价导入"
    _style_header(sheet, PRICE_HEADERS)
    sheet.column_dimensions["A"].width = 38
    sheet.column_dimensions["B"].width = 16

    notes = workbook.create_sheet("填写说明")
    notes_rows = [
        ("列名", "说明"),
        ("元件UID", "必填。必须是库存中已有元件的 UID。"),
        ("参考单价", "必填。0 到 99999999.9999，最多 4 位小数。"),
        ("匹配规则", "只按 UID 精确匹配已有元件，不新增、不删除元件。"),
        ("UID 位置", "可在元件详情页或导出 Excel 的「元件UID」列找到。"),
        ("文件格式", "仅支持 .xlsx / .csv；单次最多 1000 行。"),
    ]
    for row_index, (first, second) in enumerate(notes_rows, start=1):
        notes.cell(row=row_index, column=1, value=first)
        notes.cell(row=row_index, column=2, value=second)
    _style_header(notes, ("列名", "说明"))
    notes.column_dimensions["A"].width = 14
    notes.column_dimensions["B"].width = 80
    return workbook


def price_xlsx_response(workbook):
    import io

    from django.http import HttpResponse

    buffer = io.BytesIO()
    workbook.save(buffer)
    response = HttpResponse(buffer.getvalue(), content_type=XLSX_CONTENT_TYPE)
    response["Content-Disposition"] = (
        'attachment; filename="component-price-import-template.xlsx"; '
        f"filename*=UTF-8''{quote(PRICE_TEMPLATE_FILENAME)}"
    )
    return response
