"""API：AI 库存助手对话与个人接口配置。"""

from django.views.decorators.csrf import csrf_exempt

from assistant.forms import AIUserConfigForm
from assistant.models import AIUserConfig
from assistant.rendering import parse_answer_segments
from assistant.services import AIConfigError, AIRequestError, chat

from .auth import api_auth_required
from .utils import (
    api_methods,
    error_response,
    json_response,
    parse_body,
    validation_error_response,
)


def _config_payload(config):
    if config is None:
        return {
            "configured": False,
            "api_base_url": "",
            "model": "",
            "has_key": False,
            "is_active": True,
            "temperature": 0.3,
            "max_tokens": 800,
            "timeout": 30,
        }
    return {
        "configured": config.is_configured and config.is_active,
        "api_base_url": config.api_base_url,
        "model": config.model,
        "has_key": bool(config.api_key),
        "is_active": config.is_active,
        "temperature": config.temperature,
        "max_tokens": config.max_tokens,
        "timeout": config.timeout,
    }


@csrf_exempt
@api_methods(["GET", "POST", "PUT", "PATCH"])
@api_auth_required
def ai_config(request):
    """查看 / 修改当前账户自己的 AI 接口配置。"""
    config = AIUserConfig.objects.filter(user=request.user).first()

    if request.method == "GET":
        return json_response(_config_payload(config))

    payload = parse_body(request)
    if payload is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    existing_key = config.api_key if config else ""
    data = {
        "api_base_url": payload.get(
            "api_base_url", config.api_base_url if config else "",
        ),
        "api_key": payload.get("api_key", ""),
        "model": payload.get("model", config.model if config else "deepseek-chat"),
        "temperature": payload.get(
            "temperature", config.temperature if config else 0.3,
        ),
        "max_tokens": payload.get(
            "max_tokens", config.max_tokens if config else 800,
        ),
        "timeout": payload.get("timeout", config.timeout if config else 30),
        "is_active": payload.get(
            "is_active", config.is_active if config else True,
        ),
    }
    form = AIUserConfigForm(data, instance=config)
    if not form.is_valid():
        return validation_error_response(form)

    obj = form.save(commit=False)
    if payload.get("clear_key"):
        obj.api_key = ""
    elif not payload.get("api_key"):
        obj.api_key = existing_key
    obj.user = request.user
    obj.save()
    return json_response(_config_payload(obj))


@csrf_exempt
@api_methods(["POST"])
@api_auth_required
def ai_chat(request):
    payload = parse_body(request)
    if payload is None:
        return error_response("请求体必须是合法的 JSON 对象。", 400, "invalid_json")

    message = (payload.get("message") or "").strip()
    if not message:
        return error_response("请提供 message。", 400, "no_message")

    history = payload.get("history") or []
    if not isinstance(history, list):
        history = []

    try:
        result = chat(message, history, user=request.user)
    except AIConfigError as exc:
        return error_response(str(exc), 503, "ai_not_configured")
    except AIRequestError as exc:
        return error_response(str(exc), 502, "ai_error")

    return json_response({
        "answer": result["answer"],
        "segments": parse_answer_segments(result["answer"]),
        "model": result.get("model"),
        "usage": result.get("usage"),
    })
