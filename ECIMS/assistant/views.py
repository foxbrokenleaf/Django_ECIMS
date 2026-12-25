"""AI 库存助手页面：每个用户配置自己的 AI 接口。"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from accounts.roles import is_warehouse_admin
from components.forms import ComponentForm
from components.services import create_component_from_form, find_category_by_path
from components.models import Category

from .forms import AIUserConfigForm
from .models import AIUserConfig
from .rendering import render_answer_segments
from .services import (
    AIConfigError,
    AIRequestError,
    chat,
    get_user_config,
    suggest_component,
)

SESSION_KEY = "ai_chat_history"
MAX_SESSION_MESSAGES = 20


@login_required
def ai_chat(request):
    history = request.session.get(SESSION_KEY, [])
    config = get_user_config(request.user)

    if request.method == "POST":
        if request.POST.get("action") == "clear":
            request.session[SESSION_KEY] = []
            return redirect("assistant:chat")

        message = (request.POST.get("message") or "").strip()
        if not message:
            messages.error(request, "请输入要分析的问题。")
        else:
            try:
                result = chat(message, history, user=request.user)
            except (AIConfigError, AIRequestError) as exc:
                messages.error(request, str(exc))
            else:
                history = history + [
                    {"role": "user", "content": message},
                    {"role": "assistant", "content": result["answer"]},
                ]
                request.session[SESSION_KEY] = history[-MAX_SESSION_MESSAGES:]
                return redirect("assistant:chat")

    display_history = []
    for message in history:
        if message.get("role") == "assistant":
            display_history.append({
                **message,
                "segments": render_answer_segments(message.get("content", "")),
            })
        else:
            display_history.append({**message, "segments": []})

    return render(request, "assistant/chat.html", {
        "history": history,
        "display_history": display_history,
        "configured": bool(config and config.is_configured),
        "config": config,
        "model": config.model if config else "",
        "api_base_url": config.api_base_url if config else "",
    })


@login_required
def ai_add_component(request):
    """通过 AI 描述生成元件草稿，用户确认后才写入库存。"""
    if not is_warehouse_admin(request.user):
        raise PermissionDenied("只有仓库管理员可以通过 AI 添加元件。")

    mode = "describe"
    form = None
    description = ""
    category_exists = None
    payload = request.POST if request.method == "POST" else None
    action = (payload.get("action") if payload else "") or "suggest"

    if payload and action == "suggest":
        description = (payload.get("description") or "").strip()
        try:
            draft = suggest_component(description, user=request.user)
        except (AIConfigError, AIRequestError) as exc:
            messages.error(request, str(exc))
        else:
            draft.setdefault("is_active", True)
            category_exists = draft.get("category_exists")
            if category_exists is None:
                category_exists = bool(
                    find_category_by_path(draft.get("category_path", ""))
                )
            form = ComponentForm(initial=draft)
            mode = "confirm"
    elif payload and action == "create":
        form = ComponentForm(payload)
        category_path = (payload.get("category_path") or "").strip()
        category_exists = bool(find_category_by_path(category_path))
        if not payload.get("confirm"):
            messages.error(request, "请先勾选确认，然后再添加到库存。")
        elif form.is_valid():
            component = create_component_from_form(form, request.user)
            messages.success(
                request,
                f"元件「{component.name}」已由 AI 草稿确认并添加。",
            )
            return redirect("components:component_detail", pk=component.pk)
        mode = "confirm"

    config = get_user_config(request.user)
    return render(request, "assistant/add_component.html", {
        "mode": mode,
        "form": form,
        "description": description,
        "category_exists": category_exists,
        "category_options": [
            category.full_path
            for category in Category.objects.filter(is_active=True)
            .order_by("name")[:500]
        ],
        "configured": bool(config and config.is_configured),
    })


@login_required
def ai_settings(request):
    config = AIUserConfig.objects.filter(user=request.user).first()
    existing_key = config.api_key if config else ""

    if request.method == "POST":
        form = AIUserConfigForm(request.POST, instance=config)
        if form.is_valid():
            obj = form.save(commit=False)
            if form.cleaned_data.get("clear_key"):
                obj.api_key = ""
            elif not form.cleaned_data.get("api_key"):
                obj.api_key = existing_key
            obj.user = request.user
            obj.save()
            messages.success(request, "AI 接口配置已保存。")
            return redirect("assistant:chat")
    else:
        form = AIUserConfigForm(instance=config)

    return render(request, "assistant/settings.html", {
        "form": form,
        "config": config,
        "has_key": bool(existing_key),
    })
