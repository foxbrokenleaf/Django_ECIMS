"""AI 库存助手：组装库存上下文并调用 OpenAI 兼容的 Chat Completions API。"""

import json
import logging
import re
import urllib.error
import urllib.request

from django.db.models import F
from django.utils import timezone

from components.models import Category, Component
from components.services import find_category_by_path

from .models import AIUserConfig

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH = 4000
MAX_HISTORY_MESSAGES = 20
LOW_STOCK_LIMIT = 50
BOM_LIMIT = 3
BOM_ROW_LIMIT = 20

SYSTEM_PROMPT = """你是 ECIMS 电子元件库存管理系统中的库存分析助手。

你的任务：
1. 基于下面提供的库存数据，分析缺货风险和积压风险；
2. 优先列出风险最高的元件，并给出具体、可执行的补货建议；
3. 建议补货量可参考：BOM 需求 + 安全库存 - 当前库存，至少补到安全库存；
4. 结合供应商、存放位置、参考单价给出采购/替代建议；
5. 数据不足或没有对应元件时，明确说明「当前数据中没有」，不要编造型号、库存或供应商。

输出要求：
- 使用简体中文；
- 先给 1~3 句结论，再按主题分段，每段只聚焦一个问题；
- 需要横向对比多个元件时使用 Markdown 表格（列数不超过 6 列、行数不超过 15 行），表格内容包含型号、当前库存、安全库存、建议补货量等关键字段；
- 不要输出整篇 Markdown 文档，不要使用一级大标题，不要重复用户的问题，不要输出代码块、HTML 或脚本；
- 先给结论再列明细，避免冗长前言；补货建议优先用表格或简短列表；
- 数据不足时明确说明「当前数据中没有」，不要编造型号、库存、供应商或价格。
"""


class AIConfigError(Exception):
    """未配置 AI API。"""


class AIRequestError(Exception):
    """调用 AI API 失败。"""


def get_user_config(user):
    if user is None or not getattr(user, "is_authenticated", False):
        return None
    return AIUserConfig.objects.filter(user=user, is_active=True).first()


def is_ai_configured(user):
    config = get_user_config(user)
    return bool(config and config.is_configured)


def _bom_shortage_lines():
    """最近几个 BOM 的缺口摘要（BOM 模块可选，失败时忽略）。"""
    try:
        from boms.models import Bom
        from boms.services import analyze_bom

        lines = []
        for bom in Bom.objects.order_by("-created_at")[:BOM_LIMIT]:
            analysis = analyze_bom(bom)
            shortages = [
                row for row in analysis["rows"] if row["status"] == "shortage"
            ][:BOM_ROW_LIMIT]
            if not shortages:
                continue
            lines.append(f"BOM「{bom.name}」缺口：")
            for row in shortages:
                lines.append(
                    f"  - {row['model_number']} {row['name']}："
                    f"需求 {row['required_quantity']}，"
                    f"库存 {row['stock_quantity']}，"
                    f"缺口 {row['shortage']} {row['unit']}"
                )
        return lines
    except Exception:  # noqa: BLE001 - BOM 只是可选上下文
        logger.debug("读取 BOM 上下文失败", exc_info=True)
        return []


def build_inventory_context():
    """把当前库存整理成适合放进提示词的中文快照。"""
    active = Component.objects.filter(is_active=True)
    total = active.count()
    low_qs = active.filter(
        stock_quantity__lte=F("safety_stock"),
    ).order_by("stock_quantity")[:LOW_STOCK_LIMIT]
    low_stock_count = active.filter(
        stock_quantity__lte=F("safety_stock"),
    ).count()

    lines = [
        f"生成时间：{timezone.now().strftime('%Y-%m-%d %H:%M')}",
        f"启用元件总数：{total}；低库存元件数：{low_stock_count}",
        "",
        "低库存元件（按库存从低到高，最多 {} 条）：".format(LOW_STOCK_LIMIT),
    ]

    low_rows = list(low_qs)
    if not low_rows:
        lines.append("  - 当前没有低库存元件。")
    for component in low_rows:
        lines.append(
            f"  - {component.name} | 型号：{component.model_number}"
            f" | 制造商：{component.manufacturer or '未填写'}"
            f" | 封装：{component.package or '未填写'}"
            f" | 库存：{component.stock_quantity} {component.unit}"
            f" | 安全库存：{component.safety_stock} {component.unit}"
            f" | 存放位置：{component.storage_location or '未填写'}"
            f" | 供应商：{component.supplier or '未填写'}"
            f" | 参考单价：{component.reference_price}"
        )
    if low_stock_count > len(low_rows):
        lines.append(
            f"  （另有 {low_stock_count - len(low_rows)} 个低库存元件未列出）"
        )

    bom_lines = _bom_shortage_lines()
    if bom_lines:
        lines.append("")
        lines.append("最近 BOM 缺口：")
        lines.extend(bom_lines)

    return "\n".join(lines)


def _sanitize_history(history):
    messages = []
    for item in (history or [])[-MAX_HISTORY_MESSAGES:]:
        if not isinstance(item, dict):
            continue
        role = item.get("role")
        content = str(item.get("content") or "").strip()
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content[:MAX_MESSAGE_LENGTH]})
    return messages


def _post_chat(messages, config):
    """实际调用 AI 接口，单独抽出便于测试时 mock。"""
    base_url = (config.api_base_url or "").strip().rstrip("/")
    if not base_url:
        raise AIConfigError("尚未配置 AI 接口地址，请先到「AI 设置」填写。")

    url = f"{base_url}/chat/completions"
    payload = {
        "model": config.model,
        "messages": messages,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "stream": False,
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    api_key = (config.api_key or "").strip()
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    request = urllib.request.Request(
        url, data=data, headers=headers, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=config.timeout) as response:
            body = response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            error_body = json.loads(exc.read().decode("utf-8", "ignore"))
            detail = (
                error_body.get("error", {}).get("message")
                if isinstance(error_body, dict) else ""
            ) or ""
        except (ValueError, UnicodeDecodeError):
            detail = ""
        raise AIRequestError(
            f"AI 接口返回错误（HTTP {exc.code}）"
            + (f"：{detail}" if detail else "")
        ) from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise AIRequestError(f"无法连接 AI 接口：{exc}") from exc
    except Exception as exc:  # noqa: BLE001 - 统一转换为页面提示
        raise AIRequestError(f"AI 请求失败：{exc}") from exc

    try:
        result = json.loads(body)
        answer = result["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise AIRequestError("AI 接口返回了无法解析的内容。") from exc

    return {
        "answer": str(answer).strip(),
        "model": result.get("model") or payload["model"],
        "usage": result.get("usage"),
    }


def chat(message, history=None, user=None):
    """发送一条消息，返回 ``{answer, model, usage}``。"""
    message = (message or "").strip()
    if not message:
        raise AIRequestError("请输入问题。")
    if len(message) > MAX_MESSAGE_LENGTH:
        raise AIRequestError(f"问题不能超过 {MAX_MESSAGE_LENGTH} 个字符。")

    config = get_user_config(user)
    if config is None or not config.is_configured:
        raise AIConfigError(
            "尚未配置 AI 接口。请先在「AI 设置」中填写接口地址、API Key 和模型。"
        )

    context = build_inventory_context()
    messages = [
        {"role": "system", "content": f"{SYSTEM_PROMPT}\n\n{context}"},
        *_sanitize_history(history),
        {"role": "user", "content": message},
    ]
    return _post_chat(messages, config)


COMPONENT_DRAFT_PROMPT = """你是电子元件录入助手。请根据用户提供的元件名称、封装、参数等任意信息，
提取并补全一个待录入元件的字段，只返回一个 JSON 对象，不要 Markdown、不要解释。

JSON 字段：
{
  "name": "元件名称",
  "model_number": "型号/料号",
  "manufacturer": "制造商",
  "package": "封装，如 0603",
  "value": "参数值，如 10kΩ",
  "tolerance": "精度/容差",
  "voltage_rating": "额定电压",
  "power_rating": "额定功率",
  "description": "描述",
  "category_path": "完整品类路径，如 无源元件/贴片电阻",
  "unit": "单位，默认 个",
  "safety_stock": 0,
  "reference_price": "0.0000"
}

要求：
1. 只填写用户提供或可以合理推断的信息，不确定的字段留空字符串；
2. 不要编造具体型号、制造商或价格；
3. category_path 不确定时留空，由用户在确认页手动选择/输入；
4. 数值字段使用数字或数字字符串，不要带单位；
5. name 使用简短的规格名：类型字母 + 封装 + 参数值。
   电容：C0402 1μF；电阻：R0603 10kΩ；电感：L0603 10μH。
   微单位统一写成 μF、μH、μΩ，不要写成 uF、uH、uΩ；
   M 表示兆、m 表示毫，不要改写这两个前缀。
"""

_MICRO_UNIT_RE = re.compile(
    r"(?<=\d)\s*[uµμ]\s*(f|h|ohm|ω|a|v|w|s)\b",
    re.IGNORECASE,
)

_MICRO_SUFFIX = {
    "f": "F",
    "h": "H",
    "ohm": "Ω",
    "ω": "Ω",
    "a": "A",
    "v": "V",
    "w": "W",
    "s": "S",
}


def normalize_units(text):
    """把 uF/uH/uΩ 等统一为 μF/μH/μΩ；保留 M（兆）和 m（毫）。"""
    if text is None:
        return ""

    def replace(match):
        suffix = match.group(1).lower()
        return "μ" + _MICRO_SUFFIX.get(suffix, match.group(1).upper())

    return _MICRO_UNIT_RE.sub(replace, str(text))


def _infer_component_prefix(name, value, category_path, description):
    text = " ".join([name, value, category_path, description]).lower()
    if "电容" in text or "capacitor" in text:
        return "C"
    if "电阻" in text or "resistor" in text or "ω" in text or "Ω" in text:
        return "R"
    if "电感" in text or "inductor" in text:
        return "L"
    if "二极管" in text or "diode" in text or "led" in text:
        return "D"
    return ""


def standardize_component_name(draft):
    """按“类型字母 + 封装 + 参数值”生成易读名称。"""
    value = normalize_units(draft.get("value", ""))
    if not value:
        return normalize_units(draft.get("name", ""))

    prefix = _infer_component_prefix(
        draft.get("name", ""),
        value,
        draft.get("category_path", ""),
        draft.get("description", ""),
    )
    if not prefix:
        return normalize_units(draft.get("name", ""))

    package = re.sub(r"\s+", "", draft.get("package", "") or "")
    base = f"{prefix}{package}" if package else prefix
    return normalize_units(f"{base} {value}")


def _category_context():
    """当前启用品类路径，供 AI 优先匹配或给出新建议。"""
    paths = [
        category.full_path
        for category in Category.objects.filter(is_active=True)
        .select_related(
            "parent", "parent__parent", "parent__parent__parent",
            "parent__parent__parent__parent",
        )
        .order_by("name")[:300]
    ]
    if not paths:
        return "（当前没有任何品类）"
    return "\n".join(f"- {path}" for path in paths)

COMPONENT_DRAFT_FIELDS = (
    "name", "model_number", "manufacturer", "package", "value",
    "tolerance", "voltage_rating", "power_rating", "description",
    "category_path", "unit", "safety_stock", "reference_price",
)


def _strip_json_fence(text):
    text = (text or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return ""
    return text[start:end + 1]


def suggest_component(description, user=None):
    """让 AI 根据描述生成元件草稿；不落库，交由用户确认。"""
    description = (description or "").strip()
    if not description:
        raise AIRequestError("请描述要添加的元件，例如：贴片电阻 0603 10kΩ。")
    if len(description) > 2000:
        raise AIRequestError("描述不能超过 2000 个字符。")
    description = normalize_units(description)

    config = get_user_config(user)
    if config is None or not config.is_configured:
        raise AIConfigError(
            "尚未配置 AI 接口。请先在「AI 设置」中填写接口地址、API Key 和模型。"
        )

    messages = [
        {
            "role": "system",
            "content": (
                f"{COMPONENT_DRAFT_PROMPT}\n\n"
                "当前启用品类列表（优先选择其中一个；若都不合适，"
                "请给出新的建议品类路径，category_path 不得为空）：\n"
                f"{_category_context()}"
            ),
        },
        {"role": "user", "content": description},
    ]
    result = _post_chat(messages, config)
    raw = _strip_json_fence(result["answer"])
    try:
        data = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise AIRequestError(
            "AI 没有返回可用的元件结构，请重试或手动新增元件。"
        ) from exc
    if not isinstance(data, dict):
        raise AIRequestError("AI 返回的元件结构格式不正确，请重试。")

    draft = {}
    for field in COMPONENT_DRAFT_FIELDS:
        value = data.get(field, "")
        if value is None:
            value = ""
        draft[field] = str(value).strip()
    for field in ("value", "description", "tolerance", "voltage_rating", "power_rating"):
        draft[field] = normalize_units(draft[field])
    draft["name"] = standardize_component_name(draft)
    if not draft["unit"]:
        draft["unit"] = "个"
    if not draft["safety_stock"]:
        draft["safety_stock"] = "0"
    if not draft["reference_price"]:
        draft["reference_price"] = "0.0000"
    if not draft["category_path"]:
        draft["category_path"] = "待归类"
    draft["category_exists"] = bool(
        find_category_by_path(draft["category_path"])
    )
    return draft
