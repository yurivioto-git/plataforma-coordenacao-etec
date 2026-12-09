from django import forms


class VariosArquivosInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class VariosArquivosField(forms.FileField):
    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", VariosArquivosInput(attrs={"class": "form-control", "accept": ".xlsx,.pdf"}))
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        limpar = super().clean
        if isinstance(data, (list, tuple)):
            return [limpar(d, initial) for d in data]
        return [limpar(data, initial)]


class ImportarForm(forms.Form):
    arquivos = VariosArquivosField(
        label="Arquivos do NSA (.xlsx de faltas ou .pdf de menções)",
        help_text="Faltas: “Relação de Faltas” e/ou “Relação diária de Faltas” (.xlsx). "
                  "Menções: PDF “Divulgação dos Resultados Finais” (RESULTADO FINAL …) e/ou o relatório “Menções entregues” "
                  "(rptMencoesEntregues.xlsx), que confere os totais por componente. Várias turmas de uma vez.",
    )
    bimestre = forms.TypedChoiceField(
        label="Bimestre das menções (só para os PDFs)", required=False, coerce=int, empty_value=None,
        choices=[("", "Descobrir pelo nome do arquivo (ex.: “3º bim”)")] + [(b, f"{b}º bimestre") for b in range(1, 5)],
        widget=forms.Select(attrs={"class": "form-select"}),
    )
