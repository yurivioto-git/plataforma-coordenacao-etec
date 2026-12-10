"""Arquivamento de turmas: ao virar o ano letivo as turmas anteriores viram só consulta (nunca são apagadas)."""
from django.db import transaction
from django.utils import timezone

from frequencia.models import Alerta

from .models import Aluno, Turma, registrar


class TurmaArquivada(PermissionError):
    def __init__(self, turma):
        super().__init__(f"A turma {turma.rotulo} ({turma.ano_letivo or turma.ano}) está arquivada e só aceita consulta. "
                         "O administrador pode reabri-la em “Turmas arquivadas”.")


def exigir_aberta(turma):
    if turma.arquivada:
        raise TurmaArquivada(turma)


@transaction.atomic
def arquivar_turma(turma, usuario, motivo, formados=None):
    """Arquiva a turma: encerra alertas abertos e, se for a série final (formados=True), marca os ativos como
    concluídos. formados=None: decide pela série (a mais alta já registrada no curso)."""
    if turma.arquivada:
        return False
    if formados is None:
        series = [int(x.split()[0]) for x in Turma.objects.filter(curso=turma.curso).values_list("serie", flat=True)
                  if x.split() and x.split()[0].isdigit()]
        atual = int(turma.serie.split()[0]) if turma.serie.split() and turma.serie.split()[0].isdigit() else 0
        formados = bool(series) and atual == max(series)
    agora = timezone.now()
    turma.arquivada, turma.arquivada_em, turma.motivo_arquivamento = True, agora, motivo[:200]
    turma.save(update_fields=["arquivada", "arquivada_em", "motivo_arquivamento"])
    Alerta.objects.filter(aluno__turma=turma, resolvido_em__isnull=True).update(
        resolvido_em=agora, resolvido_automaticamente=True)
    n = 0
    if formados:
        n = turma.alunos.filter(situacao=Aluno.Situacao.ATIVO).update(situacao=Aluno.Situacao.CONCLUIDO)
    registrar(usuario, "turma arquivada",
              detalhe=f"{turma} ({turma.curso.nome}) · {motivo}" + (f" · {n} alunos concluídos" if formados else ""))
    return True


def virar_ano(curso, novo_ano, usuario):
    """Chamado quando chega a primeira importação de um ano letivo novo: arquiva as turmas de anos anteriores."""
    n = 0
    for t in Turma.objects.filter(curso=curso, arquivada=False, ano_letivo__lt=novo_ano):
        n += arquivar_turma(t, usuario, f"virada para o ano letivo {novo_ano}")
    return n


@transaction.atomic
def reabrir_turma(turma, usuario):
    turma.arquivada, turma.arquivada_em, turma.motivo_arquivamento = False, None, ""
    turma.save(update_fields=["arquivada", "arquivada_em", "motivo_arquivamento"])
    registrar(usuario, "turma reaberta", detalhe=f"{turma} ({turma.curso.nome})")


class TratarTurmaArquivada:
    """Transforma a tentativa de editar turma arquivada em aviso + volta à página anterior."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if isinstance(exception, TurmaArquivada):
            from django.contrib import messages
            from django.shortcuts import redirect
            messages.error(request, str(exception))
            return redirect(request.META.get("HTTP_REFERER") or "arquivadas")
        return None
