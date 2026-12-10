"""Cadastro de contatos da família direto na página do aluno."""
from django import forms
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST

from .acesso import alunos_visiveis
from .arquivo import exigir_aberta
from .models import ContatoResponsavel, registrar


class ContatoResponsavelForm(forms.ModelForm):
    class Meta:
        model = ContatoResponsavel
        fields = ["nome", "parentesco", "parentesco_outro", "telefone", "whatsapp"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nome, campo in self.fields.items():
            if isinstance(campo.widget, forms.CheckboxInput):
                campo.widget.attrs["class"] = "form-check-input"
            elif isinstance(campo.widget, forms.Select):
                campo.widget.attrs["class"] = "form-select form-select-sm"
            else:
                campo.widget.attrs["class"] = "form-control form-control-sm"
        self.fields["telefone"].widget.attrs.update({"placeholder": "(17) 99999-8888", "inputmode": "tel"})
        self.fields["nome"].widget.attrs["placeholder"] = "Nome"
        self.fields["parentesco_outro"].widget.attrs["placeholder"] = "Se “Outro”, qual?"

    def clean_telefone(self):
        tel = self.cleaned_data["telefone"].strip()
        if len([c for c in tel if c.isdigit()]) < 10:
            raise forms.ValidationError("Informe o telefone com DDD.")
        return tel


def _erro(request, form):
    messages.error(request, "Contato não salvo: " + "; ".join(
        f"{form.fields[k].label if k in form.fields else ''} {', '.join(v)}".strip() for k, v in form.errors.items()))


@require_POST
def adicionar(request, aluno_id):
    aluno = get_object_or_404(alunos_visiveis(request.user), pk=aluno_id)
    exigir_aberta(aluno.turma)
    form = ContatoResponsavelForm(request.POST)
    if form.is_valid():
        c = form.save(commit=False)
        c.aluno = aluno
        c.save()
        registrar(request.user, "contato da família adicionado", aluno=aluno, detalhe=str(c))
        messages.success(request, f"Contato de {c.nome} adicionado.")
    else:
        _erro(request, form)
    return redirect("aluno", pk=aluno.pk)


@require_POST
def editar(request, pk):
    c = get_object_or_404(ContatoResponsavel.objects.filter(aluno__in=alunos_visiveis(request.user)), pk=pk)
    exigir_aberta(c.aluno.turma)
    form = ContatoResponsavelForm(request.POST, instance=c)
    if form.is_valid():
        form.save()
        registrar(request.user, "contato da família alterado", aluno=c.aluno, detalhe=str(c))
        messages.success(request, f"Contato de {c.nome} atualizado.")
    else:
        _erro(request, form)
    return redirect("aluno", pk=c.aluno_id)


@require_POST
def remover(request, pk):
    c = get_object_or_404(ContatoResponsavel.objects.filter(aluno__in=alunos_visiveis(request.user)), pk=pk)
    aluno = c.aluno
    exigir_aberta(aluno.turma)
    registrar(request.user, "contato da família removido", aluno=aluno, detalhe=str(c))
    c.delete()
    messages.success(request, "Contato removido.")
    return redirect("aluno", pk=aluno.pk)
