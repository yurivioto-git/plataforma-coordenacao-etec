from django import forms


class VariosArquivosInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class VariosArquivosField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", VariosArquivosInput(attrs={"class": "form-control", "accept": ".xlsx"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        limpar = super().clean
        if isinstance(data, (list, tuple)):
            return [limpar(d, initial) for d in data]
        return [limpar(data, initial)]


class ImportarForm(forms.Form):
    arquivos = VariosArquivosField(
        label="Exportações do NSA (.xlsx)",
        help_text="“Relação de Faltas” e/ou “Relação diária de Faltas”, uma ou várias turmas de uma vez.",
    )
