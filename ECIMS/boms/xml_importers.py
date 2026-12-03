"""XML BOM 导入：自动识别结构 + 用户自定义字段映射。

支持任意层级 XML，例如立创 BOM：

    <Bom>
      <元件>
        <元件名称>贴片电阻</元件名称>
        <型号>RC0603-10K</型号>
        <数量>10</数量>
      </元件>
    </Bom>

用户选择「行节点」（如 元件），再把系统字段映射到 XML 路径
（如 元件名称、spec/model、@name）。
"""

import re
import xml.etree.ElementTree as ET

from django.db import transaction

from .importers import (
    MAX_REPORTED_ERRORS,
    BomImportError,
    _component_indexes,
    _match_component,
    _text,
)
from .models import Bom, BomItem

MAX_XML_BYTES = 2 * 1024 * 1024
MAX_XML_ROWS = 2000

MAPPING_FIELDS = (
    ("name", "元件名称"),
    ("model_number", "型号/料号"),
    ("manufacturer", "制造商"),
    ("quantity", "数量"),
    ("reference", "位号"),
    ("remark", "备注"),
    ("uid", "UID"),
)

FIELD_ALIASES = {
    "name": ("元件名称", "名称", "元件", "name", "componentname", "device"),
    "model_number": (
        "型号/料号", "型号", "料号", "型号料号", "model", "modelnumber",
        "part", "partnumber", "mpn", "supplierpart", "comment",
    ),
    "manufacturer": ("制造商", "厂商", "manufacturer", "brand", "mfr"),
    "quantity": ("数量", "qty", "quantity", "count", "num"),
    "reference": ("位号", "designator", "reference", "ref", "location"),
    "remark": ("备注", "remark", "description", "note", "comment"),
    "uid": ("uid", "uuid", "唯一标识", "唯一标识符id"),
}


def _local_name(tag):
    return str(tag).rsplit("}", 1)[-1]


def _normalize(value):
    return re.sub(r"[\s_\-/]+", "", str(value or "")).lower()


def read_xml(uploaded_file):
    """读取并校验 XML，返回（文本, 根节点）。"""
    raw = uploaded_file.read()
    if len(raw) > MAX_XML_BYTES:
        raise BomImportError("XML 文件不能超过 2MB。")

    for encoding in ("utf-8-sig", "gbk"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise BomImportError("XML 文件请使用 UTF-8 或 GBK 编码。")
    return read_xml_from_text(text)


def read_xml_from_text(text):
    """校验 XML 文本并返回（文本, 根节点）。"""
    lowered = text.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        raise BomImportError("XML 不允许包含 DOCTYPE/ENTITY 声明。")

    try:
        root = ET.fromstring(text)
    except ET.ParseError as exc:
        raise BomImportError(f"XML 解析失败：{exc}") from exc
    return text, root


def _find_rows(root, selector):
    selector = (selector or "").strip().strip("/")
    if not selector:
        return []

    segments = [seg for seg in selector.split("/") if seg]
    if len(segments) > 1:
        if _local_name(root.tag) == segments[0]:
            segments = segments[1:]
        current = [root]
        for segment in segments:
            next_level = []
            for parent in current:
                for child in parent:
                    if _local_name(child.tag) == segment:
                        next_level.append(child)
            current = next_level
        return current

    tag = segments[0]
    return [element for element in root.iter() if _local_name(element.tag) == tag]


def _field_paths(row):
    """列出某个行节点下可用于映射的相对路径。"""
    paths = []

    def add(path):
        if path and path not in paths:
            paths.append(path)

    for attr in row.attrib:
        add(f"@{attr}")

    def walk(element, prefix, depth):
        if depth > 3:
            return
        for child in element:
            name = _local_name(child.tag)
            path = f"{prefix}/{name}" if prefix else name
            for attr in child.attrib:
                add(f"{path}/@{attr}")
            if len(child) == 0:
                add(path)
            else:
                walk(child, path, depth + 1)

    walk(row, "", 0)
    return paths[:80]


def _row_candidates(root):
    counts = {}
    samples = {}
    for element in root.iter():
        tag = _local_name(element.tag)
        if tag == _local_name(root.tag) and element is root:
            continue
        counts[tag] = counts.get(tag, 0) + 1
        samples.setdefault(tag, element)

    candidates = []
    for tag, count in counts.items():
        fields = _field_paths(samples[tag])
        if not fields:
            continue
        candidates.append({
            "tag": tag,
            "path": tag,
            "count": count,
            "fields": fields,
        })

    candidates.sort(key=lambda item: (-item["count"], -len(item["fields"])))
    if not candidates:
        root_fields = _field_paths(root)
        if root_fields:
            candidates.append({
                "tag": _local_name(root.tag),
                "path": _local_name(root.tag),
                "count": 1,
                "fields": root_fields,
            })
    return candidates[:20]


def suggest_mapping(fields):
    mapping = {}
    used = set()
    for field, _label in MAPPING_FIELDS:
        aliases = tuple(_normalize(alias) for alias in FIELD_ALIASES[field])
        selected = ""
        for path in fields:
            leaf = path.split("/")[-1]
            if leaf.startswith("@"):
                leaf = leaf[1:]
            if _normalize(leaf) in aliases and path not in used:
                selected = path
                break
        mapping[field] = selected
        if selected:
            used.add(selected)
    return mapping


def inspect_xml(root):
    """返回结构信息、行节点候选与建议映射。"""
    candidates = _row_candidates(root)
    all_fields = []
    for candidate in candidates:
        for path in candidate["fields"]:
            if path not in all_fields:
                all_fields.append(path)

    suggested_row = candidates[0]["tag"] if candidates else ""
    suggested_mapping = suggest_mapping(candidates[0]["fields"]) if candidates else {
        field: "" for field, _label in MAPPING_FIELDS
    }
    return {
        "row_candidates": candidates,
        "field_paths": all_fields,
        "suggested_row_tag": suggested_row,
        "suggested_mapping": suggested_mapping,
        "mapping_fields": [
            {"key": key, "label": label}
            for key, label in MAPPING_FIELDS
        ],
    }


def _resolve_path(element, path):
    path = (path or "").strip()
    if not path:
        return ""

    if path.startswith("@"):
        return element.get(path[1:], "")

    segments = [segment for segment in path.split("/") if segment]
    attribute = None
    if segments and segments[-1].startswith("@"):
        attribute = segments[-1][1:]
        segments = segments[:-1]

    current = element
    for segment in segments:
        if segment in (".", ""):
            continue
        if segment == "..":
            continue
        found = None
        for child in current:
            if _local_name(child.tag) == segment:
                found = child
                break
        if found is None:
            # 兼容同名深层节点：在当前子树内查找第一个匹配
            for child in current.iter():
                if child is not current and _local_name(child.tag) == segment:
                    found = child
                    break
        if found is None:
            return ""
        current = found

    if attribute is not None:
        return current.get(attribute, "")
    return "".join(current.itertext()).strip()


def _values_for_row(row, mapping):
    values = {}
    for key, _label in MAPPING_FIELDS:
        values[key] = _resolve_path(row, str(mapping.get(key, ""))).strip()
    return values


def import_xml_bom(
    xml_text, row_selector, mapping, user, name, description="", source_name="",
):
    """按映射解析 XML 并保存 BOM。"""
    if not str(mapping.get("model_number", "")).strip():
        raise BomImportError("请配置「型号/料号」对应的 XML 路径。")
    if not str(mapping.get("quantity", "")).strip():
        raise BomImportError("请配置「数量」对应的 XML 路径。")
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        raise BomImportError(f"XML 解析失败：{exc}") from exc

    rows = _find_rows(root, row_selector)
    if not rows:
        raise BomImportError(f"没有找到行节点「{row_selector}」，请重新选择。")
    if len(rows) > MAX_XML_ROWS:
        raise BomImportError(f"XML 行数不能超过 {MAX_XML_ROWS}。")

    indexes = _component_indexes()
    valid_items = []
    errors = []
    matched = 0
    unmatched = 0

    for row_number, row in enumerate(rows, start=1):
        values = _values_for_row(row, mapping)
        quantity_text = values["quantity"]
        try:
            quantity = int(quantity_text)
            if quantity <= 0:
                raise ValueError
        except (TypeError, ValueError):
            errors.append({
                "row": row_number,
                "message": "数量必须是大于 0 的整数。",
                "model": values["model_number"],
            })
            continue

        match_row = {
            "UID": values["uid"],
            "型号/料号": values["model_number"],
            "制造商": values["manufacturer"],
        }
        component, match_error = _match_component(match_row, indexes)
        if component is not None:
            matched += 1
        else:
            unmatched += 1
            if match_error:
                errors.append({
                    "row": row_number,
                    "message": match_error,
                    "model": values["model_number"],
                })

        valid_items.append(BomItem(
            component=component,
            raw_name=values["name"] or (component.name if component else ""),
            raw_model=values["model_number"],
            manufacturer=values["manufacturer"],
            quantity=quantity,
            reference=values["reference"],
            remark=values["remark"],
        ))

    if not valid_items:
        raise BomImportError("没有可导入的有效行，请检查 XML 映射。")

    with transaction.atomic():
        bom = Bom.objects.create(
            name=name.strip() or "未命名 BOM",
            description=description or "",
            source_name=(source_name or "")[:255],
            source_format="xml",
            mapping=mapping,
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
        "row_selector": row_selector,
        "mapping": mapping,
    }
