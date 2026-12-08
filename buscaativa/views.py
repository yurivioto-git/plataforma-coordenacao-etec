from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from escola.acesso import alunos_visiveis
from escola.models import registrar

from .forms import ContatoForm


@require_POST
def registrar_contato(request, aluno_id):
    aluno = get_object_or_404(alunos_visiveis(request.user), pk=aluno_id)
    form = ContatoForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Confira os campos do contato: " + "; ".join(
            f"{k}: {', '.join(v)}" for k, v in form.errors.items()))
        return redirect("aluno", pk=aluno.pk)
    contato = form.save(commit=False)
    contato.aluno = aluno
    contato.registrado_por = request.user
    contato.alerta = aluno.alertas.filter(resolvido_em__isnull=True).order_by("criado_em").first()
    contato.save()
    if contato.resolver_alerta:
        aluno.alertas.filter(resolvido_em__isnull=True).update(resolvido_em=timezone.now())
    registrar(request.user, "Busca Ativa registrada", aluno=aluno, detalhe=contato.get_resultado_display())
    messages.success(request, "Contato registrado.")
    return redirect("aluno", pk=aluno.pk)
