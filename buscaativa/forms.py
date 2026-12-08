from django import forms
from django.utils import timezone

from .models import Contato


class ContatoForm(forms.ModelForm):
    class Meta:
        model = Contato
        fields = ["data", "canal", "com_quem", "resultado", "anotacoes", "resolver_alerta"]
        widgets = {
            "data": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "anotacoes": forms.Textarea(attrs={"rows": 3,
                                               "placeholder": "Evite dados de saúde ou detalhes íntimos; registre só o necessário."}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.initial.get("data"):
            self.initial["data"] = timezone.localtime().strftime("%Y-%m-%dT%H:%M")
        for nome, campo in self.fields.items():
            css = "form-check-input" if isinstance(campo.widget, forms.CheckboxInput) else "form-control"
            if isinstance(campo.widget, forms.Select):
                css = "form-select"
            campo.widget.attrs.setdefault("class", css)
