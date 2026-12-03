"""AI 库存助手页面：每个用户配置自己的 AI 接口。"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import AIUserConfigForm
from .models import AIUserConfig
from .services import AIConfigError, AIRequestError, chat, get_user_config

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

    return render(request, "assistant/chat.html", {
        "history": history,
        "configured": bool(config and config.is_configured),
        "config": config,
        "model": config.model if config else "",
        "api_base_url": config.api_base_url if config else "",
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
