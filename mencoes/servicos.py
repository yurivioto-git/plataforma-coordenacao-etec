"""Importa o PDF de Resultados (menções) e calcula o risco de PP/reprovação."""
import hashlib
import re
from collections import Counter

from django.db import transaction
from django.utils import timezone

from escola.models import Aluno, registrar
from frequencia.models import Alerta
from frequencia.servicos import CursoNaoCadastrado, achar_curso

from . import leitor_pdf
from .models import LIMITE_REPROVACAO, ImportacaoMencoes, Mencao, RiscoMencoes


class ImportacaoInvalida(Exception):
    pass


def bimestre_do_nome(nome: str):
    m = re.search(r"([1-4])\s*[º°ªo]?\s*bim", nome, re.I)
    return int(m.group(1)) if m else None


def _rm(x: str) -> str:
    return re.sub(r"\D", "", x or "").lstrip("0")


def importar_pdf(conteudo: bytes, nome_arquivo: str, usuario, bimestre: int, cursos_permitidos=None,
                 leitor=leitor_pdf.ler):
    """Devolve (importação, repetido). Levanta ImportacaoInvalida / CursoNaoCadastrado / PermissionError."""
    h = hashlib.sha256(conteudo).hexdigest()
    anterior = ImportacaoMencoes.objects.filter(arquivo_hash=h, bimestre=bimestre).first()
    if anterior:
        return anterior, True
    try:
        lido = leitor(conteudo)
    except leitor_pdf.PdfIlegivel as e:
        raise ImportacaoInvalida(str(e))
    if lido.semestre and bimestre and (bimestre <= 2) != (lido.semestre == 1):
        raise ImportacaoInvalida(
            f"o PDF é do {lido.semestre}º semestre, que não tem o {bimestre}º bimestre. Confira o bimestre escolhido.")
    if not lido.curso:
        raise ImportacaoInvalida("não consegui ler o curso no cabeçalho do PDF.")
    curso = achar_curso(lido.curso)
    if curso is None:
        raise CursoNaoCadastrado(lido.curso)
    if cursos_permitidos is not None and not cursos_permitidos.filter(pk=curso.pk).exists():
        raise PermissionError(f"Você não coordena o curso {curso}.")

    alunos_curso = Aluno.objects.filter(turma__curso=curso).select_related("turma")
    if lido.ano:
        alunos_curso = alunos_curso.filter(turma__ano_letivo=lido.ano)
    por_rm = {}
    for a in alunos_curso:
        por_rm.setdefault(_rm(a.rm), a)
    linhas = [(l, por_rm.get(_rm(l.rm))) for l in lido.alunos if l.mencoes]
    encontrados = [(l, a) for l, a in linhas if a]
    faltando = [l.rm for l, a in linhas if not a]
    if not encontrados:
        raise ImportacaoInvalida(
            "nenhum RM do PDF foi encontrado na plataforma. Importe antes a Relação de Faltas da turma no NSA.")
    turma = Counter(a.turma for _, a in encontrados).most_common(1)[0][0]
    ano = lido.ano or turma.ano_letivo

    with transaction.atomic():
        imp = ImportacaoMencoes.objects.create(
            turma=turma, ano_letivo=ano, bimestre=bimestre, arquivo_nome=nome_arquivo[:255], arquivo_hash=h,
            importado_por=usuario if getattr(usuario, "is_authenticated", False) else None,
            alunos=len(encontrados), rms_nao_encontrados=", ".join(faltando), avisos="\n".join(lido.avisos))
        ids = [a.pk for _, a in encontrados]
        Mencao.objects.filter(aluno_id__in=ids, ano_letivo=ano, bimestre=bimestre).delete()
        ordem = {c: i for i, c in enumerate(lido.componentes)}
        Mencao.objects.bulk_create([
            Mencao(aluno=a, ano_letivo=ano, bimestre=bimestre, componente=c, ordem=ordem.get(c, 99), valor=v,
                   importacao=imp)
            for l, a in encontrados for c, v in l.mencoes.items()
        ])
        for _, a in encontrados:
            recalcular_risco(a)
    registrar(usuario, "importação menções", detalhe=f"{bimestre}º bim {turma} ({nome_arquivo})")
    return imp, False


def recalcular_risco(aluno):
    """Atualiza o risco do aluno pelo bimestre mais recente e abre/fecha o alerta de menções."""
    ultima = aluno.mencoes.order_by("-ano_letivo", "-bimestre").values("ano_letivo", "bimestre").first()
    if not ultima:
        RiscoMencoes.objects.filter(aluno=aluno).delete()
        _alerta(aluno, None)
        return None
    ano, bim = ultima["ano_letivo"], ultima["bimestre"]
    com_i = list(aluno.mencoes.filter(ano_letivo=ano, bimestre=bim, valor="I").order_by("ordem")
                 .values_list("componente", flat=True))
    anterior = None
    if bim > 1 and aluno.mencoes.filter(ano_letivo=ano, bimestre=bim - 1).exists():
        anterior = aluno.mencoes.filter(ano_letivo=ano, bimestre=bim - 1, valor="I").count()
    risco, _ = RiscoMencoes.objects.update_or_create(aluno=aluno, defaults={
        "ano_letivo": ano, "bimestre": bim, "quantidade_i": len(com_i), "componentes_i": ";".join(com_i),
        "quantidade_i_anterior": anterior, "nivel": RiscoMencoes.nivel_para(len(com_i)),
    })
    _alerta(aluno, risco)
    return risco


def descrever_risco(risco):
    n = risco.quantidade_i
    final = risco.bimestre == 4
    texto = f"{n} {'menção I' if n == 1 else 'menções I'} no {risco.bimestre}º bimestre ({', '.join(risco.lista_i)})"
    if n >= LIMITE_REPROVACAO:
        return texto + (" – retenção" if final else " – risco de reprovação")
    return texto + (" – Progressão Parcial" if final else " – risco de Progressão Parcial")


def _alerta(aluno, risco):
    vale = bool(risco and risco.quantidade_i and aluno.situacao == Aluno.Situacao.ATIVO)
    aberto = Alerta.objects.filter(aluno=aluno, tipo=Alerta.Tipo.MENCOES, resolvido_em__isnull=True).first()
    if vale:
        detalhe = descrever_risco(risco)[:200]
        if not aberto:
            Alerta.objects.create(aluno=aluno, tipo=Alerta.Tipo.MENCOES, detalhe=detalhe)
        elif aberto.detalhe != detalhe:
            aberto.detalhe = detalhe
            aberto.save(update_fields=["detalhe", "atualizado_em"])
    elif aberto:
        aberto.resolvido_em = timezone.now()
        aberto.resolvido_automaticamente = True
        aberto.save(update_fields=["resolvido_em", "resolvido_automaticamente", "atualizado_em"])
