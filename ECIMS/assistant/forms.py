"""AI 接口配置表单（每个用户一份）。"""

from django import forms

from .models import AIUserConfig


class AIUserConfigForm(forms.ModelForm):
    clear_key = forms.BooleanField(
        label="清除已保存的 API Key", required=False,
    )

    class Meta:
        model = AIUserConfig
        fields = (
            "api_base_url", "api_key", "model",
            "temperature", "max_tokens", "timeout", "is_active",
        )
        widgets = {
            "api_key": forms.PasswordInput(
                render_value=False,
                attrs={"autocomplete": "new-password"},
            ),
            "api_base_url": forms.TextInput(attrs={
                "placeholder": "https://api.deepseek.com/v1",
            }),
            "model": forms.TextInput(attrs={"placeholder": "deepseek-chat"}),
            "temperature": forms.NumberInput(
                attrs={"step": "0.1", "min": "0", "max": "2"},
            ),
            "max_tokens": forms.NumberInput(
                attrs={"step": "1", "min": "1", "max": "4000"},
            ),
            "timeout": forms.NumberInput(
                attrs={"step": "1", "min": "1", "max": "120"},
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            if isinstance(widget, forms.CheckboxInput):
                widget.attrs["class"] = "form-check-input"
            elif isinstance(widget, forms.Select):
                widget.attrs["class"] = "form-select"
            else:
                widget.attrs["class"] = "form-control"

        if self.instance and self.instance.pk:
            # 不回显已保存的密钥；留空表示保持原值
            self.initial["api_key"] = ""
            self.fields["api_key"].initial = ""
            self.fields["api_key"].help_text = (
                "留空表示保持当前密钥；勾选下方选项可清除。"
            )
            self.fields["api_key"].required = False
        else:
            self.fields["api_key"].help_text = (
                "本地 Ollama 等无需密钥的服务可以留空。"
            )

    def clean_api_base_url(self):
        url = (self.cleaned_data.get("api_base_url") or "").strip().rstrip("/")
        if url and not (url.startswith("http://") or url.startswith("https://")):
            raise forms.ValidationError("接口地址必须以 http:// 或 https:// 开头。")
        return url

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("is_active"):
            if not cleaned.get("api_base_url"):
                self.add_error("api_base_url", "启用时需要填写接口地址。")
            if not cleaned.get("model"):
                self.add_error("model", "启用时需要填写模型名称。")
        return cleaned
