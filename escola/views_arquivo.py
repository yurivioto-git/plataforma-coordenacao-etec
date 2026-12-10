"""Turmas arquivadas: consulta, arquivamento manual e reabertura."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .acesso import cursos_gerenciaveis, turmas_visiveis
from .arquivo import arquivar_turma, reabrir_turma
from .models import Aluno


def arquivadas(request):
    turmas = (turmas_visiveis(request.user).filter(arquivada=True).select_related("curso")
              .order_by("curso__nome", "-ano_letivo", "serie", "nome"))
    gerenciaveis = set(cursos_gerenciaveis(request.user).values_list("pk", flat=True))
    grupos = {}
    for t in turmas:
        t.n_alunos = t.alunos.count()
        t.n_concluidos = t.alunos.filter(situacao=Aluno.Situacao.CONCLUIDO).count()
        t.pode_gerenciar = t.curso_id in gerenciaveis
        grupos.setdefault((t.curso, t.ano_letivo), []).append(t)
    return render(request, "escola/arquivadas.html", {"grupos": [(c, a, ts) for (c, a), ts in grupos.items()]})


def _turma_gerenciavel(request, pk):
    t = get_object_or_404(turmas_visiveis(request.user).select_related("curso"), pk=pk)
    if not cursos_gerenciaveis(request.user).filter(pk=t.curso_id).exists():
        raise PermissionDenied("Só o coordenador do curso pode fazer isso.")
    return t


@require_POST
def arquivar(request, pk):
    t = _turma_gerenciavel(request, pk)
    formados = request.POST.get("formados") == "1"
    if arquivar_turma(t, request.user, "arquivada manualmente", formados=formados):
        messages.success(request, f"{t.rotulo} arquivada. Ela continua disponível para consulta em “Turmas arquivadas”.")
    return redirect("arquivadas")


@require_POST
def reabrir(request, pk):
    t = _turma_gerenciavel(request, pk)
    if t.arquivada:
        reabrir_turma(t, request.user)
        messages.success(request, f"{t.rotulo} reaberta.")
    return redirect("turma", pk=t.pk)
