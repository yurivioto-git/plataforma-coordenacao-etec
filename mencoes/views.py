from io import BytesIO

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from escola.acesso import turmas_visiveis
from escola.models import Aluno, registrar

from .models import LIMITE_REPROVACAO, Mencao

CORES = {"I": "F8D7DA", "R": "FFF3CD", "B": "D1E7DD", "MB": "A3CFBB"}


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
    """Planilha de acompanhamento da turma: uma aba por bimestre + resumo.

    Por padrão só com RM (para apresentar a pais e professores sem expor nomes – LGPD).
    Com ?nomes=1 inclui os nomes, para uso interno da coordenação."""
    turma = get_object_or_404(turmas_visiveis(request.user).select_related("curso"), pk=pk)
    com_nomes = request.GET.get("nomes") == "1"
    ms = list(Mencao.objects.filter(aluno__turma=turma).select_related("aluno", "aluno__frequencia"))
    ano = max((m.ano_letivo for m in ms), default=turma.ano_letivo)
    ms = [m for m in ms if m.ano_letivo == ano]
    bims = sorted({m.bimestre for m in ms})

    wb = Workbook()
    wb.remove(wb.active)
    fino = Side(style="thin", color="999999")
    borda = Border(left=fino, right=fino, top=fino, bottom=fino)
    negrito = Font(bold=True)
    cab_fill = PatternFill("solid", fgColor="DDE3EA")
    resumo_linhas = []
    for b in bims:
        do_bim = [m for m in ms if m.bimestre == b]
        comps = []
        for m in sorted(do_bim, key=lambda m: m.ordem):
            if m.componente not in comps:
                comps.append(m.componente)
        alunos = sorted({m.aluno for m in do_bim}, key=lambda a: (a.nome if com_nomes else a.rm))
        grade = {(m.aluno_id, m.componente): m.valor for m in do_bim}
        ws = wb.create_sheet(f"{b}º Bimestre")
        ws["A1"] = f"Acompanhamento dos alunos – {turma.curso.nome} – {turma.rotulo} – {b}º bimestre de {ano}"
        ws["A1"].font = Font(bold=True, size=13)
        ws["A2"] = ("Menções: MB, B, R e I (insatisfatória). Até 3 componentes com I no resultado final = "
                    "Progressão Parcial; 4 ou mais = retenção.")
        ws["A2"].font = Font(italic=True, size=9)
        cab = ["RM"] + (["NOME"] if com_nomes else []) + comps + ["Total de I", "FREQ %", "Situação"]
        ws.append([])
        ws.append(cab)
        lin_cab = ws.max_row
        for c in range(1, len(cab) + 1):
            cel = ws.cell(lin_cab, c)
            cel.font, cel.fill, cel.border = negrito, cab_fill, borda
            cel.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        n_pp = n_rep = 0
        for a in alunos:
            vals = [grade.get((a.pk, c), "") for c in comps]
            qtd = vals.count("I")
            n_pp += 1 if 1 <= qtd < LIMITE_REPROVACAO else 0
            n_rep += 1 if qtd >= LIMITE_REPROVACAO else 0
            f = getattr(a, "frequencia", None)
            ws.append([a.rm] + ([a.nome] if com_nomes else []) + vals +
                      [qtd, float(f.percentual) if f else None, situacao(qtd, b)])
            r = ws.max_row
            for c in range(1, len(cab) + 1):
                cel = ws.cell(r, c)
                cel.border = borda
                if c > 1 + com_nomes:
                    cel.alignment = Alignment(horizontal="center")
                if cel.value in CORES:
                    cel.fill = PatternFill("solid", fgColor=CORES[cel.value])
            if qtd >= LIMITE_REPROVACAO:
                ws.cell(r, len(cab)).font = Font(bold=True, color="B02A37")
                ws.cell(r, len(cab) - 2).font = Font(bold=True, color="B02A37")
        # Totais por componente
        ws.append([])
        ws.append(["Total de I por componente"] + ([""] if com_nomes else []) +
                  [sum(1 for a in alunos if grade.get((a.pk, c)) == "I") for c in comps])
        ws.cell(ws.max_row, 1).font = negrito
        ws.append([])
        ws.append([f"Alunos com 1 a 3 I (risco de PP): {n_pp}"])
        ws.append([f"Alunos com 4 ou mais I (risco de reprovação): {n_rep}"])
        ws.append([f"Alunos avaliados: {len(alunos)}"])
        ws.column_dimensions["A"].width = 24 if not com_nomes else 9
        if com_nomes:
            ws.column_dimensions["B"].width = 38
        primeira = 2 + com_nomes
        for c in range(primeira, primeira + len(comps)):
            ws.column_dimensions[get_column_letter(c)].width = 7
        ws.column_dimensions[get_column_letter(len(cab))].width = 20
        ws.row_dimensions[lin_cab].height = 45
        ws.freeze_panes = ws.cell(lin_cab + 1, primeira)
        resumo_linhas.append([f"{b}º", len(alunos), sum(v == "I" for v in grade.values()), n_pp, n_rep])

    ws = wb.create_sheet("Resumo", 0)
    ws["A1"] = f"Resumo – {turma.curso.nome} – {turma.rotulo} – {ano}"
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([])
    ws.append(["Bimestre", "Alunos avaliados", "Total de I", "Alunos com 1–3 I (PP)", "Alunos com 4+ I (reprovação)"])
    for c in range(1, 6):
        ws.cell(3, c).font, ws.cell(3, c).fill = negrito, cab_fill
        ws.column_dimensions[get_column_letter(c)].width = 22
    for linha in resumo_linhas:
        ws.append(linha)
    if not bims:
        ws.append(["Nenhuma menção importada para esta turma."])

    saida = BytesIO()
    wb.save(saida)
    registrar(request.user, "planilha de menções", detalhe=f"{turma} {'com nomes' if com_nomes else 'só RM'}")
    nome = f"Acompanhamento {turma.rotulo} {ano}{'' if com_nomes else ' (RM)'}.xlsx".replace("–", "-").replace("ª", "a")
    resp = HttpResponse(saida.getvalue(),
                        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    resp["Content-Disposition"] = f'attachment; filename="{nome}"'
    return resp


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
    return imp


def detalhe_importacao(request, pk):
    imp = _importacao(request, pk)
    candidatos = list(imp.alunos_sem_mencao)
    componentes = []
    for m in imp.mencoes.order_by("ordem"):
        if m.componente not in componentes:
            componentes.append(m.componente)
    pendencias = list(imp.pendencias.select_related("aluno", "sugestao"))
    registrar(request.user, "consulta importação de menções", detalhe=str(imp))
    return render(request, "mencoes/detalhe_importacao.html", {
        "imp": imp,
        "abertas": [p for p in pendencias if not p.resolvida_em],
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
