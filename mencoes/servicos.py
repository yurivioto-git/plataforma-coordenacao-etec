"""Importa o PDF de Resultados (menções) e calcula o risco de PP/reprovação."""
import hashlib
import re
from collections import Counter

from django.db import transaction
from django.utils import timezone

from escola.models import Aluno, Turma, registrar
from frequencia.models import Alerta
from frequencia.servicos import CursoNaoCadastrado, achar_curso, vincular_coordenador

from . import leitor_pdf
from .models import LIMITE_REPROVACAO, ImportacaoMencoes, Mencao, PendenciaMencoes, RiscoMencoes


class ImportacaoInvalida(Exception):
    pass


def bimestre_do_nome(nome: str):
    m = re.search(r"([1-4])\s*[º°ªo]?\s*bim", nome, re.I)
    return int(m.group(1)) if m else None


def _rm(x: str) -> str:
    return re.sub(r"\D", "", x or "").lstrip("0")


def importar_pdf(conteudo: bytes, nome_arquivo: str, usuario, bimestre: int, cursos_permitidos=None,
                 vincular=False, leitor=leitor_pdf.ler):
    """Devolve (importação, repetido). Levanta ImportacaoInvalida / CursoNaoCadastrado / PermissionError."""
    h = hashlib.sha256(conteudo).hexdigest()
    anterior = ImportacaoMencoes.objects.filter(arquivo_hash=h, bimestre=bimestre).first()
    reprocessar = None
    if anterior:
        # Mesmo PDF enviado de novo: só relê se a importação anterior ficou incompleta e ninguém corrigiu nada
        # à mão (para não apagar correções feitas na tela de detalhes).
        tem_correcao = anterior.pendencias.filter(resolvida_em__isnull=False).exists()
        if tem_correcao or not (anterior.precisa_atencao or anterior.rms_nao_encontrados):
            return anterior, True
        reprocessar = anterior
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
    if vincular:
        vincular_coordenador(usuario, curso)

    alunos_curso = Aluno.objects.filter(turma__curso=curso).select_related("turma")
    if lido.ano:
        alunos_curso = alunos_curso.filter(turma__ano_letivo=lido.ano)
    por_rm = {}
    for a in alunos_curso:
        por_rm.setdefault(_rm(a.rm), a)
    linhas = [(l, por_rm.get(_rm(l.rm)) if l.rm else None) for l in lido.alunos if l.mencoes or l.ilegiveis]
    encontrados = [(l, a) for l, a in linhas if a]
    faltando = [(l, a) for l, a in linhas if not a]
    if not encontrados:
        raise ImportacaoInvalida(
            "nenhum RM do PDF foi encontrado na plataforma. Importe antes a Relação de Faltas da turma no NSA.")
    turma = Counter(a.turma for _, a in encontrados).most_common(1)[0][0]
    ano = lido.ano or turma.ano_letivo
    ordem = {c: i for i, c in enumerate(lido.componentes)}

    with transaction.atomic():
        afetados = []
        if reprocessar:
            afetados = list(Aluno.objects.filter(mencoes__importacao=reprocessar).distinct())
            reprocessar.delete()  # apaga também as menções e pendências dessa leitura
        imp = ImportacaoMencoes.objects.create(
            turma=turma, ano_letivo=ano, bimestre=bimestre, arquivo_nome=nome_arquivo[:255], arquivo_hash=h,
            importado_por=usuario if getattr(usuario, "is_authenticated", False) else None,
            alunos=len(encontrados), rms_nao_encontrados=", ".join(l.rm or "(ilegível)" for l, _ in faltando),
            avisos="\n".join(lido.avisos))
        ids = [a.pk for _, a in encontrados]
        antigas = {(m.aluno_id, m.componente): m.valor
                   for m in Mencao.objects.filter(aluno_id__in=ids, ano_letivo=ano, bimestre=bimestre)}
        Mencao.objects.filter(aluno_id__in=ids, ano_letivo=ano, bimestre=bimestre).delete()
        Mencao.objects.bulk_create([
            Mencao(aluno=a, ano_letivo=ano, bimestre=bimestre, componente=c, ordem=ordem.get(c, 99), valor=v,
                   importacao=imp)
            for l, a in encontrados for c, v in l.mencoes.items()
        ])
        novas = {(a.pk, c): v for l, a in encontrados for c, v in l.mencoes.items()}
        imp.substituidas = sum(1 for k in antigas if k in novas)
        imp.divergentes = sum(1 for k, v in antigas.items() if k in novas and novas[k] != v)
        livres = [a for a in por_rm.values() if a.situacao == Aluno.Situacao.ATIVO and a.turma_id == turma.pk
                  and a.pk not in ids]
        for l, _ in faltando:
            PendenciaMencoes.objects.create(
                importacao=imp, tipo=PendenciaMencoes.Tipo.RM, rm_lido=l.rm, mencoes=l.mencoes,
                componentes_ordem=ordem, sugestao=_sugerir(l.rm, livres), pagina=l.pagina, linha=l.linha)
        for l, a in encontrados:
            for comp in l.ilegiveis:
                PendenciaMencoes.objects.create(
                    importacao=imp, tipo=PendenciaMencoes.Tipo.CELULA, rm_lido=l.rm, componente=comp,
                    componentes_ordem=ordem, aluno=a, pagina=l.pagina, linha=l.linha)
        for a in {a.pk: a for a in [a for _, a in encontrados] + afetados}.values():
            recalcular_risco(a)
    registrar(usuario, "importação menções", detalhe=f"{bimestre}º bim {turma} ({nome_arquivo})")
    return imp, False


def _distancia(a: str, b: str):
    if len(a) != len(b):
        return 99
    return sum(x != y for x, y in zip(a, b))


def _sugerir(rm_lido, candidatos):
    """Aluno da turma que ficou sem menção e cujo RM só difere em 1 dígito do lido (erro de OCR)."""
    alvo = _rm(rm_lido)
    achados = [a for a in candidatos if _distancia(_rm(a.rm), alvo) <= 1]
    return achados[0] if len(achados) == 1 else None


def associar_rm(pendencia, aluno, usuario):
    """Grava, para o aluno escolhido, as menções lidas de uma linha cujo RM não foi reconhecido."""
    imp = pendencia.importacao
    with transaction.atomic():
        Mencao.objects.filter(aluno=aluno, ano_letivo=imp.ano_letivo, bimestre=imp.bimestre).delete()
        Mencao.objects.bulk_create([
            Mencao(aluno=aluno, ano_letivo=imp.ano_letivo, bimestre=imp.bimestre, componente=c,
                   ordem=pendencia.componentes_ordem.get(c, 99), valor=v, importacao=imp)
            for c, v in pendencia.mencoes.items()])
        pendencia.aluno = aluno
        pendencia.resolvida_em = timezone.now()
        pendencia.resolvida_por = usuario
        pendencia.save()
        imp.alunos = imp.turma.alunos.filter(mencoes__importacao=imp).distinct().count()
        imp.save(update_fields=["alunos"])
        recalcular_risco(aluno)
    registrar(usuario, "menções: RM associado à mão", aluno=aluno,
              detalhe=f"RM lido {pendencia.rm_lido} → {aluno.rm} ({imp.bimestre}º bim)")


def lancar_mencao(pendencia, valor, usuario):
    imp = pendencia.importacao
    aluno = pendencia.aluno
    with transaction.atomic():
        Mencao.objects.update_or_create(
            aluno=aluno, ano_letivo=imp.ano_letivo, bimestre=imp.bimestre, componente=pendencia.componente,
            defaults={"valor": valor, "ordem": pendencia.componentes_ordem.get(pendencia.componente, 99),
                      "importacao": imp})
        pendencia.resolvida_em = timezone.now()
        pendencia.resolvida_por = usuario
        pendencia.save()
        recalcular_risco(aluno)
    registrar(usuario, "menções: lançamento manual", aluno=aluno,
              detalhe=f"{pendencia.componente}={valor} ({imp.bimestre}º bim)")


def lancar_manual(importacao, aluno, valores: dict, usuario):
    """Lança à mão as menções de um aluno que não apareceu no PDF."""
    ordem = {}
    for m in Mencao.objects.filter(importacao=importacao):
        ordem.setdefault(m.componente, m.ordem)
    with transaction.atomic():
        for comp, valor in valores.items():
            Mencao.objects.update_or_create(
                aluno=aluno, ano_letivo=importacao.ano_letivo, bimestre=importacao.bimestre, componente=comp,
                defaults={"valor": valor, "ordem": ordem.get(comp, 99), "importacao": importacao})
        importacao.alunos = importacao.turma.alunos.filter(mencoes__importacao=importacao).distinct().count()
        importacao.save(update_fields=["alunos"])
        recalcular_risco(aluno)
    registrar(usuario, "menções: lançamento manual", aluno=aluno,
              detalhe=f"{len(valores)} componentes ({importacao.bimestre}º bim)")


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


def importar_resumo(conteudo: bytes, nome_arquivo: str, usuario, cursos_permitidos=None, vincular=False):
    """Importa o “Menções entregues” (totais por componente). Devolve a lista de (turma, ano, bimestre) afetados."""
    from . import resumo as rs
    from .models import ResumoMencoes
    linhas = rs.ler(conteudo)
    h = hashlib.sha256(conteudo).hexdigest()
    afetados, ordem = [], {}
    with transaction.atomic():
        for l in linhas:
            curso = achar_curso(l.curso)
            if curso is None:
                raise CursoNaoCadastrado(l.curso)
            if cursos_permitidos is not None and not cursos_permitidos.filter(pk=curso.pk).exists():
                raise PermissionError(f"Você não coordena o curso {curso}.")
            if vincular:
                vincular_coordenador(usuario, curso)
            turma = (Turma.objects.filter(curso=curso, serie__iexact=l.serie, nome__iexact=l.turma)
                     .order_by("-ano_letivo", "-ano").first())
            if turma is None:
                raise ImportacaoInvalida(
                    f"a turma {l.serie} {l.turma} não existe na plataforma. Importe antes a Relação de Faltas dela.")
            ano = turma.ano_letivo or timezone.localdate().year
            ResumoMencoes.objects.update_or_create(
                turma=turma, ano_letivo=ano, bimestre=l.bimestre, componente=l.componente[:80],
                defaults=dict(mb=l.mb, b=l.b, r=l.r, i=l.i, arquivo_nome=nome_arquivo[:255], arquivo_hash=h,
                              importado_por=usuario if getattr(usuario, "is_authenticated", False) else None))
            if (turma, ano, l.bimestre) not in afetados:
                afetados.append((turma, ano, l.bimestre))
    registrar(usuario, "importação resumo menções", detalhe=f"{nome_arquivo}"[:300])
    return afetados


def conferir_resumo(turma, ano, bimestre):
    """Compara os totais do NSA com as menções lidas do PDF. None se não há resumo."""
    from . import resumo as rs
    from .models import ResumoMencoes
    resumos = list(ResumoMencoes.objects.filter(turma=turma, ano_letivo=ano, bimestre=bimestre))
    if not resumos:
        return None
    menc = Mencao.objects.filter(aluno__turma=turma, ano_letivo=ano, bimestre=bimestre).values_list("componente", "valor")
    return rs.comparar(resumos, menc)
