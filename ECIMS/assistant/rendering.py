"""把 AI 回答整理为分段内容，并安全渲染为 HTML。

AI 助手不再把整段 Markdown 直接塞进一个消息气泡，而是：
- 按标题/段落拆成多个段落（分段展示）；
- 把 Markdown 表格转换成真正的 HTML 表格；
- 把无序/有序列表转换成 HTML 列表；
- 所有文本先转义，再转换少量行内格式，避免 XSS。
"""

import html
import re

from django.utils.safestring import mark_safe

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*\s*$")
_UL_RE = re.compile(r"^\s*[-*+]\s+(.*)$")
_OL_RE = re.compile(r"^\s*\d+[.)]\s+(.*)$")
_TABLE_SEP_RE = re.compile(r"^:?-{3,}:?$")
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
_CODE_RE = re.compile(r"`([^`]+)`")
_RULE_LINES = {"---", "***", "___"}


def _split_table_row(line):
    value = line.strip()
    if value.startswith("|"):
        value = value[1:]
    if value.endswith("|"):
        value = value[:-1]
    return [cell.strip() for cell in value.split("|")]


def _is_table_separator(cells):
    return bool(cells) and all(_TABLE_SEP_RE.match(cell) for cell in cells)


def _is_table_start(lines, index):
    if index + 1 >= len(lines) or "|" not in lines[index]:
        return False
    return _is_table_separator(_split_table_row(lines[index + 1]))


def _flush_segment(segments, current):
    if current["blocks"]:
        segments.append(current)


def parse_answer_segments(content):
    """把回答解析成 ``[{"title", "blocks"}]``，blocks 为结构化内容。"""
    text = str(content or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = text.split("\n")
    segments = []
    current = {"title": "", "blocks": []}
    index = 0

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()

        if not stripped:
            index += 1
            continue

        heading = _HEADING_RE.match(stripped)
        if heading:
            _flush_segment(segments, current)
            current = {"title": heading.group(2).strip(), "blocks": []}
            index += 1
            continue

        if stripped in _RULE_LINES:
            index += 1
            continue

        if stripped.startswith("```"):
            code_lines = []
            index += 1
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code_lines.append(lines[index])
                index += 1
            if index < len(lines):
                index += 1
            current["blocks"].append({
                "type": "code",
                "text": "\n".join(code_lines),
            })
            continue

        if _is_table_start(lines, index):
            headers = _split_table_row(lines[index])
            index += 2
            rows = []
            while (
                index < len(lines)
                and lines[index].strip()
                and "|" in lines[index]
                and not _HEADING_RE.match(lines[index].strip())
            ):
                rows.append(_split_table_row(lines[index]))
                index += 1
            current["blocks"].append({
                "type": "table",
                "headers": headers,
                "rows": rows,
            })
            continue

        unordered = _UL_RE.match(stripped)
        ordered = _OL_RE.match(stripped)
        if unordered or ordered:
            is_ordered = bool(ordered)
            pattern = _OL_RE if is_ordered else _UL_RE
            items = []
            while index < len(lines):
                match = pattern.match(lines[index].strip())
                if not match:
                    break
                items.append(match.group(1).strip())
                index += 1
            current["blocks"].append({
                "type": "list",
                "ordered": is_ordered,
                "items": items,
            })
            continue

        paragraph = []
        while index < len(lines):
            candidate = lines[index].strip()
            if not candidate:
                break
            if (
                _HEADING_RE.match(candidate)
                or candidate.startswith("```")
                or _is_table_start(lines, index)
                or _UL_RE.match(candidate)
                or _OL_RE.match(candidate)
                or candidate in _RULE_LINES
            ):
                break
            paragraph.append(candidate)
            index += 1
        current["blocks"].append({
            "type": "paragraph",
            "text": "\n".join(paragraph),
        })

    _flush_segment(segments, current)

    if not segments:
        segments = [{
            "title": "",
            "blocks": [{"type": "paragraph", "text": text}],
        }]
    return segments


def _render_inline(text):
    escaped = html.escape(str(text or ""))
    escaped = _BOLD_RE.sub(lambda m: f"<strong>{m.group(1)}</strong>", escaped)
    escaped = _CODE_RE.sub(lambda m: f"<code>{m.group(1)}</code>", escaped)
    return escaped.replace("\n", "<br>")


def _render_table(headers, rows):
    head = "".join(f"<th>{_render_inline(cell)}</th>" for cell in headers)
    body_rows = []
    for row in rows:
        cells = row + [""] * max(0, len(headers) - len(row))
        body = "".join(
            f"<td>{_render_inline(cell)}</td>" for cell in cells[:len(headers)]
        )
        body_rows.append(f"<tr>{body}</tr>")
    return (
        '<div class="table-responsive mb-2">'
        '<table class="table table-sm table-bordered align-middle mb-0">'
        f"<thead><tr>{head}</tr></thead>"
        f"<tbody>{''.join(body_rows)}</tbody>"
        "</table></div>"
    )


def _render_blocks(blocks):
    parts = []
    for block in blocks:
        kind = block.get("type")
        if kind == "table":
            parts.append(_render_table(block.get("headers", []), block.get("rows", [])))
        elif kind == "list":
            tag = "ol" if block.get("ordered") else "ul"
            items = "".join(
                f"<li>{_render_inline(item)}</li>" for item in block.get("items", [])
            )
            parts.append(f'<{tag} class="mb-2 ps-3">{items}</{tag}>')
        elif kind == "code":
            parts.append(
                '<pre class="bg-light border rounded p-2 small mb-2">'
                f"<code>{html.escape(str(block.get('text', '')))}</code></pre>"
            )
        else:
            parts.append(
                f'<p class="mb-2">{_render_inline(block.get("text", ""))}</p>'
            )
    return "".join(parts)


def render_answer_segments(content):
    """返回适合模板渲染的分段列表：``[{"title", "html"}]``。"""
    segments = parse_answer_segments(content)
    return [
        {
            "title": segment["title"],
            "html": mark_safe(_render_blocks(segment["blocks"])),
        }
        for segment in segments
    ]
