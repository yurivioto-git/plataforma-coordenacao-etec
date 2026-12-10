"""Grava no banco o que foi lido das exportações do NSA e recalcula os alertas."""
import hashlib
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from escola.arquivo import exigir_aberta, virar_ano
from escola.models import Aluno, Curso, Turma, mesma_habilitacao, mesma_habilitacao_com_sufixo, registrar

from . import nsa
from .models import Alerta, FaltaDiaria, FrequenciaComponente, FrequenciaResumo, Importacao


class CursoNaoCadastrado(Exception):
    def __init__(self, habilitacao):
        super().__init__(
            f"O curso “{habilitacao}” ainda não está cadastrado. Peça ao administrador para cadastrá-lo "
            "(Admin › Cursos) com este texto em “habilitação no NSA”."
        )
        self.habilitacao = habilitacao


MSG_CURSO_ALHEIO = ("O curso “{curso}” já está cadastrado e não é seu. Por segurança a plataforma não junta cursos "
                    "automaticamente: peça ao administrador para vinculá-lo a você ou para separar as turmas.")


def _hash(conteudo: bytes) -> str:
    return hashlib.sha256(conteudo).hexdigest()


def achar_curso(habilitacao: str, usuario=None):
    """1) igualdade exata com qualquer curso (ou grafia cadastrada); 2) tolerância de sufixo APENAS entre os cursos
    que o próprio usuário coordena. Nunca junta cursos de coordenadores diferentes."""
    for curso in Curso.objects.all():
        if any(mesma_habilitacao(habilitacao, g) for g in curso.grafias()):
            return curso
    if usuario is not None and getattr(usuario, "is_authenticated", False):
        for curso in Curso.objects.filter(coordenadores=usuario):
            if any(mesma_habilitacao_com_sufixo(habilitacao, g) for g in curso.grafias()):
                curso.adicionar_grafia(habilitacao)
                registrar(usuario, "grafia de curso adicionada", detalhe=f"{curso.nome}: {habilitacao}")
                return curso
    return None


def _curso(habilitacao: str, usuario, criar: bool) -> Curso:
    curso = achar_curso(habilitacao, usuario)
    if curso:
        return curso
    if not criar:
        raise CursoNaoCadastrado(habilitacao)
    curso = Curso.objects.create(nome=habilitacao.split(" - ")[0].title(), habilitacao_nsa=habilitacao)
    if usuario is not None and usuario.is_authenticated:
        curso.coordenadores.add(usuario)
    return curso


@transaction.atomic
def importar(conteudo: bytes, nome_arquivo: str, usuario=None, cursos_permitidos=None, criar_curso=False):
    """Importa um arquivo. Retorna (Importacao, já_importado: bool).

    cursos_permitidos: queryset de cursos em que o usuário pode importar (None = todos).
    """
    rel = nsa.ler(conteudo)
    cab = rel.cabecalho
    curso = _curso(cab.habilitacao, usuario, criar_curso)
    if cursos_permitidos is not None and not cursos_permitidos.filter(pk=curso.pk).exists():
        raise PermissionError(MSG_CURSO_ALHEIO.format(curso=curso))
    turma, _ = Turma.objects.get_or_create(curso=curso, ano=cab.ano, serie=cab.serie, nome=cab.turma)
    letivo = (cab.periodo_fim or cab.periodo_inicio or timezone.localdate()).year
    exigir_aberta(turma)
    virar_ano(curso, letivo, usuario)
    if turma.ano_letivo is None or letivo > turma.ano_letivo:
        turma.ano_letivo = letivo
        turma.save(update_fields=["ano_letivo"])

    h = _hash(conteudo)
    anterior = Importacao.objects.filter(turma=turma, arquivo_hash=h).first()
    if anterior:
        return anterior, True

    referencia = cab.periodo_fim or timezone.localdate()
    imp = Importacao(
        turma=turma, tipo=rel.tipo, arquivo_nome=nome_arquivo[:255], arquivo_hash=h,
        periodo_inicio=cab.periodo_inicio, periodo_fim=cab.periodo_fim,
        importado_por=usuario if getattr(usuario, "is_authenticated", False) else None,
    )

    registros = 0
    for dado in rel.alunos:
        aluno, criado = Aluno.objects.get_or_create(turma=turma, rm=dado.rm, defaults={"nome": dado.nome})
        if not criado and aluno.nome != dado.nome:
            aluno.nome = dado.nome
            aluno.save(update_fields=["nome"])
        if rel.tipo == "relacao":
            if dado.data_matricula and aluno.data_matricula != dado.data_matricula:
                aluno.data_matricula = dado.data_matricula
                aluno.save(update_fields=["data_matricula"])
            resumo, _ = FrequenciaResumo.objects.get_or_create(
                aluno=aluno, defaults={"aulas": 0, "faltas": 0, "percentual": 100, "referencia": referencia})
            resumo.aulas, resumo.faltas, resumo.percentual = dado.aulas, dado.faltas, dado.percentual
            resumo.referencia = referencia
            resumo.save()
            registros += 1
        else:
            registros += _gravar_diaria(aluno, dado, cab, referencia)

    imp.alunos = len(rel.alunos)
    imp.registros = registros
    imp.save()
    recalcular_alertas(turma)
    registrar(usuario, "importação NSA", detalhe=f"{imp.get_tipo_display()} {turma} ({nome_arquivo})")
    return imp, False


def _gravar_diaria(aluno, dado: nsa.AlunoDiario, cab, referencia) -> int:
    # Substitui os dias do período coberto pelo arquivo.
    q = FaltaDiaria.objects.filter(aluno=aluno)
    if cab.periodo_inicio and cab.periodo_fim:
        q = q.filter(data__range=(cab.periodo_inicio, cab.periodo_fim))
    q.delete()
    novos = [
        FaltaDiaria(aluno=aluno, data=d, componente=c.nome[:150], faltas=f)
        for c in dado.componentes for d, f in c.faltas_por_dia.items()
    ]
    FaltaDiaria.objects.bulk_create(novos, batch_size=2000)

    FrequenciaComponente.objects.filter(aluno=aluno).delete()
    FrequenciaComponente.objects.bulk_create([
        FrequenciaComponente(
            aluno=aluno, componente=c.nome[:150], aulas=c.aulas, faltas=c.faltas,
            percentual=(c.percentual if c.percentual is not None
                        else (Decimal(100) if not c.aulas else Decimal(100) * (c.aulas - c.faltas) / c.aulas)
                        ).quantize(Decimal("0.01")),
        )
        for c in dado.componentes
    ])

    aulas, faltas = dado.aulas, dado.faltas
    perc = Decimal(100) if not aulas else (Decimal(100) * (aulas - faltas) / aulas).quantize(Decimal("0.01"))
    resumo, _ = FrequenciaResumo.objects.get_or_create(
        aluno=aluno, defaults={"aulas": aulas, "faltas": faltas, "percentual": perc, "referencia": referencia})
    resumo.aulas, resumo.faltas, resumo.percentual, resumo.referencia = aulas, faltas, perc, referencia
    resumo.faltas_consecutivas = dado.dias_ausente_seguidos()
    resumo.save()
    return len(novos)


def recalcular_alertas(turma: Turma):
    """Abre alertas novos e encerra automaticamente os que deixaram de valer."""
    minimo = Decimal(str(settings.ALERTA_FREQUENCIA_MINIMA))
    dias = settings.ALERTA_DIAS_CONSECUTIVOS
    agora = timezone.now()
    for aluno in turma.alunos.select_related("frequencia"):
        resumo = getattr(aluno, "frequencia", None)
        ativo = aluno.situacao == Aluno.Situacao.ATIVO
        condicoes = {
            Alerta.Tipo.FREQUENCIA: (
                ativo and resumo is not None and resumo.percentual < minimo,
                f"Frequência {resumo.percentual}% (mínimo {minimo}%)" if resumo else "",
            ),
            Alerta.Tipo.CONSECUTIVAS: (
                ativo and resumo is not None and (resumo.faltas_consecutivas or 0) >= dias,
                f"{resumo.faltas_consecutivas if resumo else 0} dias letivos seguidos sem comparecer",
            ),
        }
        for tipo, (vale, detalhe) in condicoes.items():
            aberto = Alerta.objects.filter(aluno=aluno, tipo=tipo, resolvido_em__isnull=True).first()
            if vale and not aberto:
                Alerta.objects.create(aluno=aluno, tipo=tipo, detalhe=detalhe)
            elif vale and aberto and aberto.detalhe != detalhe:
                aberto.detalhe = detalhe
                aberto.save(update_fields=["detalhe", "atualizado_em"])
            elif not vale and aberto:
                aberto.resolvido_em = agora
                aberto.resolvido_automaticamente = True
                aberto.save(update_fields=["resolvido_em", "resolvido_automaticamente", "atualizado_em"])
