from django.http import HttpResponse
from django.shortcuts import get_object_or_404

from escola.acesso import turmas_visiveis
from escola.models import Aluno, registrar

from . import exportar, relatorio
from .models import LIMITE_REPROVACAO, Mencao



def tabela_aluno(aluno):
    """Menções do ano letivo mais recente: componentes nas linhas, bimestres nas colunas."""
    ano = aluno.mencoes.order_by("-ano_letivo").values_list("ano_letivo", flat=True).first()
    if not ano:
        return None
    ms = list(aluno.mencoes.filter(ano_letivo=ano))
    bims = sorted({m.bimestre for m in ms})
    comps = []
    for m in sorted(ms, key=lambda m: (-m.bimestre, m.ordem)):  # ordem do PDF mais recente
        if m.componente not in comps:
            comps.append(m.componente)
    grade = {(m.componente, m.bimestre): m.valor for m in ms}
    linhas = [{"componente": c, "valores": [grade.get((c, b), "") for b in bims]} for c in comps]
    total_i = [sum(1 for c in comps if grade.get((c, b)) == "I") for b in bims]
    return {"ano": ano, "bimestres": bims, "linhas": linhas, "total_i": total_i}


def situacao(qtd_i, bimestre):
    if not qtd_i:
        return "Sem I"
    if bimestre == 4:
        return "Retenção" if qtd_i >= LIMITE_REPROVACAO else "Progressão Parcial"
    return "Risco de reprovação" if qtd_i >= LIMITE_REPROVACAO else "Risco de PP"


def planilha_turma(request, pk):
    """Planilha de acompanhamento da turma (Excel): resumo + uma aba por bimestre, com gráficos por disciplina.

    Por padrão só com RM (para apresentar a pais e professores sem expor nomes – LGPD).
    Com ?nomes=1 inclui os nomes, para uso interno da coordenação."""
    turma = get_object_or_404(turmas_visiveis(request.user).select_related("curso"), pk=pk)
    com_nomes = request.GET.get("nomes") == "1"
    rel = relatorio.montar(turma, com_nomes)
    registrar(request.user, "planilha de menções", detalhe=f"{turma} {'com nomes' if com_nomes else 'só RM'}")
    resp = HttpResponse(exportar.excel(rel),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{_nome_arquivo(turma, rel, com_nomes)}.xlsx"'
    return resp


def relatorio_pdf(request, pk):
    turma = get_object_or_404(turmas_visiveis(request.user).select_related("curso"), pk=pk)
    com_nomes = request.GET.get("nomes") == "1"
    bim = request.GET.get("bim")
    rel = relatorio.montar(turma, com_nomes)
    registrar(request.user, "relatório PDF de menções", detalhe=f"{turma} {'com nomes' if com_nomes else 'só RM'}")
    resp = HttpResponse(exportar.pdf(rel, int(bim) if bim and bim.isdigit() else None), content_type="application/pdf")
    resp["Content-Disposition"] = f'attachment; filename="{_nome_arquivo(turma, rel, com_nomes)}.pdf"'
    return resp


GRUPOS_BIM = {
    "sem_i": ("Sem nenhum I", lambda l: l["total_i"] == 0),
    "pp": ("1 a 3 I · risco de PP", lambda l: l["nivel"] == "pp"),
    "reprovacao": ("4 ou mais I · risco de reprovação", lambda l: l["nivel"] == "reprovacao"),
    "com_i": ("Com pelo menos 1 I", lambda l: l["total_i"] > 0),
}
GRUPOS_CONS = {
    "hoje_pp": ("Risco de PP hoje", lambda l: l["nivel_hoje"] == "pp"),
    "hoje_rep": ("Risco de reprovação hoje", lambda l: l["nivel_hoje"] == "reprovacao"),
    "cons_pp": ("Risco de PP no acumulado", lambda l: l["nivel_cons"] == "pp"),
    "cons_rep": ("Risco de reprovação no acumulado", lambda l: l["nivel_cons"] == "reprovacao"),
    "persistentes": ("Com I persistente (2+ bimestres)", lambda l: bool(l["persistentes"])),
    "piorou": ("Piorou no último bimestre", lambda l: l["tendencia"] == "piorou"),
    "melhorou": ("Melhorou no último bimestre", lambda l: l["tendencia"] == "melhorou"),
}


def _grupo(request, tabela, linhas):
    """Filtra as linhas pelo card clicado (?grupo=). Devolve (linhas, rótulo ou None)."""
    chave = request.GET.get("grupo")
    if chave in tabela:
        rotulo, teste = tabela[chave]
        return [l for l in linhas if teste(l)], rotulo
    return linhas, None


def apresentacao(request, pk):
    """“Ver na tela”: página para projetar nas reuniões de pais e professores (só RM, a menos que ?nomes=1)."""
    turma = get_object_or_404(turmas_visiveis(request.user).select_related("curso"), pk=pk)
    com_nomes = request.GET.get("nomes") == "1"
    rel = relatorio.montar(turma, com_nomes)
    bim = request.GET.get("bim")
    if bim == "consolidado" and rel.consolidado:
        registrar(request.user, "consolidado de menções", detalhe=f"{turma} {'com nomes' if com_nomes else 'só RM'}")
        cons = rel.consolidado
        graficos = {"componentes": cons.componentes, "por": cons.por_componente,
                    "risco": {"hoje": [cons.kpis["hoje_pp"], cons.kpis["hoje_rep"]],
                              "acumulado": [cons.kpis["cons_pp"], cons.kpis["cons_rep"]]}}
        linhas, grupo = _grupo(request, GRUPOS_CONS, cons.linhas)
        return render(request, "mencoes/consolidado.html", {
            "linhas": linhas, "grupo": grupo,
            "turma": turma, "rel": rel, "cons": cons, "graficos": graficos, "com_nomes": com_nomes,
            "regra": exportar.REGRA_CONSOLIDADO})
    b = rel.bimestre(int(bim) if bim and bim.isdigit() else None)
    registrar(request.user, "apresentação de menções", detalhe=f"{turma} {'com nomes' if com_nomes else 'só RM'}")
    graficos = None
    if b:
        evo = rel.evolucao_por_componente
        graficos = {
            "componentes": b.componentes,
            "contagem": b.contagem,
            "cores": relatorio.COR_VALOR,
            "distribuicao": {"rotulos": ["0", "1", "2", "3", "4+"], "valores": list(b.distribuicao.values())},
            "evolucao": {"rotulos": [f"{e['bimestre']}º bim" for e in rel.evolucao],
                         "pp": [e["pp"] for e in rel.evolucao], "reprovacao": [e["reprovacao"] for e in rel.evolucao]},
            "evolucao_disciplinas": {"componentes": evo["componentes"],
                                     "series": [{"rotulo": f"{x['bimestre']}º bimestre", "valores": x["valores"]}
                                                for x in evo["series"]]},
        }
    linhas, grupo = _grupo(request, GRUPOS_BIM, b.linhas) if b else ([], None)
    return render(request, "mencoes/apresentacao.html", {
        "linhas": linhas, "grupo": grupo,
        "turma": turma, "rel": rel, "b": b, "graficos": graficos, "com_nomes": com_nomes,
        "fundo": relatorio.COR_FUNDO, "regra": exportar.REGRA,
    })


def _nome_arquivo(turma, rel, com_nomes):
    nome = f"Acompanhamento {turma.rotulo} {rel.ano}{'' if com_nomes else ' (RM)'}"
    return nome.replace("–", "-").replace("ª", "a")


# ---------------------------------------------------------------- detalhe da importação e correções
from django.contrib import messages  # noqa: E402
from django.shortcuts import redirect, render  # noqa: E402
from django.views.decorators.http import require_POST  # noqa: E402

from escola.acesso import cursos_gerenciaveis, exigir_curso  # noqa: E402
from escola.models import Aluno  # noqa: E402

from . import servicos  # noqa: E402
from .models import ImportacaoMencoes, PendenciaMencoes  # noqa: E402


def _importacao(request, pk, gerenciar=False):
    imp = get_object_or_404(ImportacaoMencoes.objects.select_related("turma__curso"), pk=pk)
    exigir_curso(request.user, imp.turma.curso, gerenciar=gerenciar)
    if gerenciar and request.method == "POST":
        from escola.arquivo import exigir_aberta
        exigir_aberta(imp.turma)
    return imp


def detalhe_importacao(request, pk):
    imp = _importacao(request, pk)
    candidatos = imp.sem_mencao_reais
    esperados = imp.sem_mencao_esperados
    componentes = []
    for m in imp.mencoes.order_by("ordem"):
        if m.componente not in componentes:
            componentes.append(m.componente)
    pendencias = list(imp.pendencias.select_related("aluno", "sugestao"))
    registrar(request.user, "consulta importação de menções", detalhe=str(imp))
    return render(request, "mencoes/detalhe_importacao.html", {
        "imp": imp,
        "abertas": [p for p in pendencias if not p.resolvida_em and not imp.pendencia_esperada(p)],
        "esperadas": [p for p in pendencias if not p.resolvida_em and imp.pendencia_esperada(p)],
        "esperados": esperados,
        "resolvidas": [p for p in pendencias if p.resolvida_em],
        "candidatos": candidatos,
        "componentes": componentes,
        "valores": Mencao.Valor.choices,
        "pode_corrigir": cursos_gerenciaveis(request.user).filter(pk=imp.turma.curso_id).exists(),
    })


@require_POST
def associar_rm(request, pk):
    p = get_object_or_404(PendenciaMencoes, pk=pk, tipo=PendenciaMencoes.Tipo.RM, resolvida_em=None)
    imp = _importacao(request, p.importacao_id, gerenciar=True)
    if request.POST.get("acao") == "descartar":
        from django.utils import timezone
        p.resolvida_em, p.resolvida_por, p.descartada = timezone.now(), request.user, True
        p.save()
        registrar(request.user, "menções: linha descartada", detalhe=f"RM lido {p.rm_lido} ({imp})")
        messages.info(request, f"Linha do RM {p.rm_lido} descartada.")
    else:
        aluno = get_object_or_404(imp.turma.alunos, pk=request.POST.get("aluno") or 0)
        servicos.associar_rm(p, aluno, request.user)
        messages.success(request, f"Menções do RM {p.rm_lido} lançadas para {aluno.nome} (RM {aluno.rm}).")
    return redirect("detalhe_importacao_mencoes", pk=imp.pk)


@require_POST
def lancar_celula(request, pk):
    p = get_object_or_404(PendenciaMencoes, pk=pk, tipo=PendenciaMencoes.Tipo.CELULA, resolvida_em=None)
    imp = _importacao(request, p.importacao_id, gerenciar=True)
    valor = request.POST.get("valor")
    if valor not in Mencao.Valor.values:
        messages.error(request, "Escolha a menção (MB, B, R ou I).")
    else:
        servicos.lancar_mencao(p, valor, request.user)
        messages.success(request, f"{p.componente} de {p.aluno.nome} lançado: {valor}.")
    return redirect("detalhe_importacao_mencoes", pk=imp.pk)


@require_POST
def lancar_aluno(request, pk, aluno_id):
    imp = _importacao(request, pk, gerenciar=True)
    aluno = get_object_or_404(imp.turma.alunos, pk=aluno_id)
    componentes = list(dict.fromkeys(imp.mencoes.order_by("ordem").values_list("componente", flat=True)))
    valores = {c: request.POST.get(f"m{i}") for i, c in enumerate(componentes)}
    valores = {c: v for c, v in valores.items() if v in Mencao.Valor.values}
    if not valores:
        messages.error(request, "Escolha ao menos uma menção para lançar.")
    else:
        servicos.lancar_manual(imp, aluno, valores, request.user)
        messages.success(request, f"{len(valores)} menções lançadas para {aluno.nome} (RM {aluno.rm}).")
    return redirect("detalhe_importacao_mencoes", pk=imp.pk)


def conferencia(request, pk, bimestre):
    """Compara o relatório “Menções entregues” do NSA com as menções lidas do PDF, por componente."""
    turma = get_object_or_404(turmas_visiveis(request.user), pk=pk)
    ano = turma.ano_letivo
    comp = servicos.conferir_resumo(turma, ano, bimestre)
    tem_pdf = Mencao.objects.filter(aluno__turma=turma, ano_letivo=ano, bimestre=bimestre).exists()
    registrar(request.user, "consulta conferência de menções", detalhe=f"{turma} {bimestre}º bim")
    return render(request, "mencoes/conferencia.html", {"turma": turma, "bimestre": bimestre, "comp": comp,
                                                         "tem_pdf": tem_pdf})


@require_POST
def marcar_conferida(request, pk):
    """“Está tudo certo / ignorar”: tira o ⚠ de uma importação (ou o devolve com acao=reabrir)."""
    from django.utils import timezone
    imp = _importacao(request, pk, gerenciar=True)
    if request.POST.get("acao") == "reabrir":
        imp.conferida_em = imp.conferida_por = None
    else:
        imp.conferida_em, imp.conferida_por = timezone.now(), request.user
    imp.save(update_fields=["conferida_em", "conferida_por"])
    registrar(request.user, "menções: conferência " + ("reaberta" if not imp.conferida_em else "marcada como ok"),
              detalhe=str(imp))
    messages.success(request, "Conferência marcada como ok." if imp.conferida_em else "Conferência reaberta.")
    return redirect("detalhe_importacao_mencoes", pk=imp.pk)
