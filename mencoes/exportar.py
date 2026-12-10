"""Gera a planilha Excel e o PDF do relatório de menções (mesmo conteúdo da tela de apresentação)."""
from io import BytesIO

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference, Series
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .relatorio import COR_FUNDO, COR_VALOR, VALORES

NOMES_VALOR = {"I": "I (insatisfatório)", "R": "R (regular)", "B": "B (bom)", "MB": "MB (muito bom)"}
REGRA = ("Menções: MB, B, R e I (insatisfatória). Até 3 componentes com I no resultado final = Progressão Parcial; "
         "4 ou mais = retenção. FREQ % = frequência atual do aluno.")
REGRA_CONSOLIDADO = ("Consolidado do ano: “hoje” = menções I do último bimestre importado; “acumulado (pior cenário)” = "
                     "componentes diferentes com I em qualquer bimestre, sem descontar recuperação; “persistente” = "
                     "I em 2 ou mais bimestres. Mesmas faixas: 1 a 3 I = risco de PP; 4 ou mais = risco de reprovação.")
FINO = Side(style="thin", color="999999")
BORDA = Border(left=FINO, right=FINO, top=FINO, bottom=FINO)
NEGRITO = Font(bold=True)
CINZA = PatternFill("solid", fgColor="D3D3D3")


GRAFICOS_ABAIXO = False  # só para conferir o visual na conversão para PDF


def _pagina(ws, ultima_coluna, ultima_linha):
    """Impressão em paisagem, uma página de largura, só a tabela e os totais (os gráficos ficam ao lado)."""
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "5:5"
    if not GRAFICOS_ABAIXO:
        ws.print_area = f"A1:{get_column_letter(ultima_coluna)}{ultima_linha}"


def _legenda(rel, b):
    t = rel.turma
    return (f"Habilitação: {t.curso.nome.upper()}   Turma: {t.nome}   Módulo/Série: {t.serie}   "
            f"Ano: {rel.ano}   {b.numero}º bimestre")


def _grafico(titulo, cats, series, largura=22, altura=9.5, rotulos=True):
    ch = BarChart()
    ch.type, ch.grouping, ch.title = "col", "clustered", titulo
    ch.width, ch.height = largura, altura
    for s in series:
        ch.series.append(s)
    ch.set_categories(cats)
    ch.y_axis.majorGridlines = None
    ch.y_axis.delete = False
    ch.x_axis.delete = False
    ch.y_axis.scaling.min = 0
    if rotulos:
        ch.dataLabels = DataLabelList()
        ch.dataLabels.showVal = True
        for attr in ("showSerName", "showCatName", "showLegendKey", "showPercent"):
            setattr(ch.dataLabels, attr, False)
    ch.legend = None if len(series) == 1 else ch.legend
    if len(series) > 1:
        ch.legend.position = "b"
    return ch


def _serie(ws, linha, col_ini, col_fim, titulo, cor):
    s = Series(Reference(ws, min_col=col_ini, max_col=col_fim, min_row=linha), title=titulo)
    s.graphicalProperties = GraphicalProperties(solidFill=cor.lstrip("#"))
    s.graphicalProperties.line.solidFill = cor.lstrip("#")
    return s


def _aba_bimestre(wb, rel, b):
    ws = wb.create_sheet(f"{b.numero}º Bimestre")
    nomes = rel.com_nomes
    c0 = 2 + nomes                      # primeira coluna de componente
    n = len(b.componentes)
    c_total, c_freq, c_sit = c0 + n, c0 + n + 1, c0 + n + 2
    ws["A1"] = f"Acompanhamento dos alunos – {rel.titulo} – {b.numero}º bimestre"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = _legenda(rel, b)
    ws["A3"] = REGRA
    ws["A3"].font = Font(italic=True, size=9)
    cab = ["RM"] + (["NOME"] if nomes else []) + b.componentes + ["Total de I", "FREQ %", "Situação"]
    LC = 5
    for j, t in enumerate(cab, 1):
        c = ws.cell(LC, j, t)
        c.font, c.fill, c.border = NEGRITO, CINZA, BORDA
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, l in enumerate(b.linhas, LC + 1):
        vals = [l["rm"]] + ([l["nome"]] if nomes else []) + l["valores"] + [l["total_i"], l["freq"], l["situacao"]]
        for j, v in enumerate(vals, 1):
            c = ws.cell(i, j, v)
            c.border = BORDA
            if j >= c0:
                c.alignment = Alignment(horizontal="center")
            if v in COR_FUNDO and c0 <= j < c_total:
                c.fill = PatternFill("solid", fgColor=COR_FUNDO[v])
                if v == "I":
                    c.font = Font(bold=True, color="9C0006")
        ws.cell(i, c_total).font = Font(bold=True, color="B02A37" if l["total_i"] >= 4 else "000000")
        if l["freq"] is not None:
            ws.cell(i, c_freq).number_format = "0.00"
            if l["freq"] < 75:
                ws.cell(i, c_freq).font = Font(bold=True, color="B02A37")
        if l["nivel"] == "reprovacao":
            ws.cell(i, c_sit).font = Font(bold=True, color="B02A37")
        elif l["nivel"] == "pp":
            ws.cell(i, c_sit).font = Font(bold=True, color="9C6500")
    ultima = LC + len(b.linhas)
    # Totais por disciplina (iguais às linhas “Total de I/R/B/MB por Disciplina” da planilha manual).
    lt = ultima + 1
    linhas_total = {}
    for k, v in enumerate(VALORES):
        r = lt + k
        linhas_total[v] = r
        ws.cell(r, c0 - 1, f"Total de {v} por Disciplina").font = NEGRITO
        for j, q in enumerate(b.contagem[v]):
            c = ws.cell(r, c0 + j, q)
            c.alignment, c.border = Alignment(horizontal="center"), BORDA
            c.fill = PatternFill("solid", fgColor=COR_FUNDO[v])
    # Resumo da turma
    k = b.kpis
    r = lt + len(VALORES) + 1
    resumo = [("Alunos avaliados", k["avaliados"]), ("Alunos matriculados (ativos)", k["ativos"]),
              ("Alunos com 1 a 3 I (risco de PP)", k["pp"]), ("Alunos com 4 ou mais I (risco de reprovação)", k["reprovacao"]),
              ("Alunos sem I", k["sem_i"]), ("Total de I na turma", k["total_i"])]
    ws.cell(r, 1, "Resumo da turma").font = Font(bold=True, size=12)
    for t, v in resumo:
        r += 1
        ws.cell(r, 1, t)
        ws.cell(r, c0 + 2 if nomes else c0 + 1, v).font = NEGRITO
    r += 2
    ws.cell(r, 1, "Alunos por quantidade de I").font = Font(bold=True, size=12)
    r_dist = r + 1
    for j, (rot, q) in enumerate(b.distribuicao.items()):
        ws.cell(r_dist, c0 + j, "4+" if rot.startswith("4") else rot).font = NEGRITO
        ws.cell(r_dist, c0 + j).alignment = Alignment(horizontal="center")
        ws.cell(r_dist + 1, c0 + j, q).alignment = Alignment(horizontal="center")
    ws.cell(r_dist + 1, c0 - 1, "Alunos")
    r = r_dist + 3
    ws.cell(r, 1, "Em acompanhamento (1 ou mais I)").font = Font(bold=True, size=12)
    ws.cell(r + 1, 1, ", ".join(b.em_acompanhamento) or "Nenhum")
    ws.cell(r + 2, 1, "Transferências / inativos").font = Font(bold=True, size=12)
    ws.cell(r + 3, 1, ", ".join(b.transferidos) or "Nenhum")
    # Larguras
    ws.column_dimensions["A"].width = 30 if not nomes else 9
    if nomes:
        ws.column_dimensions["B"].width = 38
    for c in range(c0, c_total):
        ws.column_dimensions[get_column_letter(c)].width = 7
    ws.column_dimensions[get_column_letter(c_total)].width = 9
    ws.column_dimensions[get_column_letter(c_freq)].width = 9
    ws.column_dimensions[get_column_letter(c_sit)].width = 20
    ws.row_dimensions[LC].height = 36
    ws.freeze_panes = ws.cell(LC + 1, c0)
    _pagina(ws, c_sit, ws.max_row)
    # Gráficos à direita da tabela (como na planilha manual)
    cats = Reference(ws, min_col=c0, max_col=c_total - 1, min_row=LC)
    col_graf = get_column_letter(c_sit + 2)
    base = ws.max_row + 2
    pos = (lambda desloc: f"A{base + desloc}") if GRAFICOS_ABAIXO else (lambda desloc: f"{col_graf}{LC + desloc}")
    g1 = _grafico(f"{rel.turma.serie.split()[0]}ª série – Total de I por disciplina ({b.numero}º bim)", cats,
                  [_serie(ws, linhas_total["I"], c0, c_total - 1, "Total de I", COR_VALOR["I"])])
    ws.add_chart(g1, pos(0))
    g2 = _grafico(f"{rel.turma.serie.split()[0]}ª série – Menções por disciplina ({b.numero}º bim)", cats,
                  [_serie(ws, linhas_total[v], c0, c_total - 1, NOMES_VALOR[v], COR_VALOR[v]) for v in VALORES],
                  altura=11)
    ws.add_chart(g2, pos(21))
    cats_d = Reference(ws, min_col=c0, max_col=c0 + len(b.distribuicao) - 1, min_row=r_dist)
    g3 = _grafico("Alunos por quantidade de I", cats_d,
                  [_serie(ws, r_dist + 1, c0, c0 + len(b.distribuicao) - 1, "Alunos", "#6c757d")],
                  largura=14, altura=8)
    ws.add_chart(g3, pos(44))
    return ws


def _aba_resumo(wb, rel):
    ws = wb.create_sheet("Resumo", 0)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws["A1"] = f"Resumo das menções – {rel.titulo}"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = REGRA
    ws["A2"].font = Font(italic=True, size=9)
    cab = ["Bimestre", "Alunos avaliados", "Total de I", "Alunos com 1–3 I (risco de PP)",
           "Alunos com 4+ I (risco de reprovação)", "Alunos sem I", "Frequência média (atual)"]
    for j, t in enumerate(cab, 1):
        c = ws.cell(4, j, t)
        c.font, c.fill, c.border = NEGRITO, CINZA, BORDA
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = 20
    ws.row_dimensions[4].height = 45
    for i, e in enumerate(rel.evolucao, 5):
        for j, v in enumerate([f"{e['bimestre']}º", e["avaliados"], e["total_i"], e["pp"], e["reprovacao"],
                               e["sem_i"], e["media_freq"]], 1):
            c = ws.cell(i, j, v)
            c.border, c.alignment = BORDA, Alignment(horizontal="center")
    if not rel.bimestres:
        ws.cell(5, 1, "Nenhuma menção importada para esta turma.")
        return
    ult = 4 + len(rel.bimestres)
    cats = Reference(ws, min_col=1, min_row=5, max_row=ult)
    s1 = Series(Reference(ws, min_col=4, min_row=5, max_row=ult), title="1–3 I (risco de PP)")
    s1.graphicalProperties = GraphicalProperties(solidFill="F4A259")
    s2 = Series(Reference(ws, min_col=5, min_row=5, max_row=ult), title="4+ I (risco de reprovação)")
    s2.graphicalProperties = GraphicalProperties(solidFill="D62828")
    ws.add_chart(_grafico("Alunos em risco por bimestre", cats, [s1, s2], largura=16, altura=8), "I4")
    # Total de I por disciplina em cada bimestre
    evo = rel.evolucao_por_componente
    r0 = ult + 3
    ws.cell(r0 - 1, 1, "Total de I por disciplina, bimestre a bimestre").font = Font(bold=True, size=12)
    ws.cell(r0, 1, "Bimestre").font = NEGRITO
    for j, c in enumerate(evo["componentes"], 2):
        x = ws.cell(r0, j, c)
        x.font, x.fill, x.border = NEGRITO, CINZA, BORDA
        x.alignment = Alignment(horizontal="center")
    cores = ["#9ecae1", "#4292c6", "#08519c", "#08306b"]
    for k, s in enumerate(evo["series"], 1):
        ws.cell(r0 + k, 1, f"{s['bimestre']}º bimestre").font = NEGRITO
        for j, v in enumerate(s["valores"], 2):
            ws.cell(r0 + k, j, v).alignment = Alignment(horizontal="center")
    n = len(evo["componentes"])
    cats2 = Reference(ws, min_col=2, max_col=1 + n, min_row=r0)
    series = []
    for k, s in enumerate(evo["series"], 1):
        series.append(_serie(ws, r0 + k, 2, 1 + n, f"{s['bimestre']}º bimestre", cores[(k - 1) % 4]))
    ws.add_chart(_grafico("Total de I por disciplina em cada bimestre", cats2, series, largura=26, altura=10),
                 f"A{r0 + len(evo['series']) + 3}")


def _aba_consolidado(wb, rel):
    cons = rel.consolidado
    if not cons:
        return
    ws = wb.create_sheet("Consolidado", 1)
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws["A1"] = f"Consolidado do ano – {rel.titulo}"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = REGRA_CONSOLIDADO
    ws["A2"].font = Font(italic=True, size=9)
    k = cons.kpis
    ws["A3"] = (f"Risco de PP: {k['hoje_pp']} hoje / {k['cons_pp']} acumulado · Risco de reprovação: {k['hoje_rep']} hoje / "
                f"{k['cons_rep']} acumulado · I persistente: {k['persistentes']} · piorou: {k['piorou']} · melhorou: {k['melhorou']}")
    nomes = rel.com_nomes
    cab = ["RM"] + (["Nome"] if nomes else []) + [f"I no {n}º bim" for n in cons.bimestres] + [
        "Tendência", "Situação hoje", "Qtd. acumulada", "Componentes com I (acumulado)", "Situação consolidada",
        "I persistente em"]
    for j, t in enumerate(cab, 1):
        c = ws.cell(5, j, t)
        c.font, c.fill, c.border = NEGRITO, CINZA, BORDA
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(j)].width = 14
    ws.row_dimensions[5].height = 40
    ncol = len(cab)
    ws.column_dimensions[get_column_letter(ncol - 2)].width = 44
    ws.column_dimensions[get_column_letter(ncol)].width = 30
    ws.column_dimensions[get_column_letter(ncol - 1)].width = 22
    if nomes:
        ws.column_dimensions["B"].width = 34
    tend = {"piorou": "▲ piorou", "melhorou": "▼ melhorou", "igual": "= igual", "": ""}
    for i, l in enumerate(cons.linhas, 6):
        linha = [l["rm"]] + ([l["nome"]] if nomes else []) + ["–" if v is None else v for v in l["i_por_bim"]] + [
            tend[l["tendencia"]], l["situacao_hoje"], len(l["acumulado"]), ", ".join(l["acumulado"]),
            l["situacao_cons"], ", ".join(l["persistentes"]) or "–"]
        for j, v in enumerate(linha, 1):
            c = ws.cell(i, j, v)
            c.border = BORDA
            c.alignment = Alignment(horizontal="left" if j in (ncol - 2, ncol) else "center", wrap_text=True)
        fim_cor = {"reprovacao": "F8D7DA", "pp": "FFF3CD"}
        if l["nivel_cons"] in fim_cor:
            for j in (ncol - 3, ncol - 1):
                ws.cell(i, j).fill = PatternFill("solid", fgColor=fim_cor[l["nivel_cons"]])
        if l["nivel_hoje"] in fim_cor:
            ws.cell(i, ncol - 4 if False else len(cons.bimestres) + 2 + nomes + 1).fill = PatternFill(
                "solid", fgColor=fim_cor[l["nivel_hoje"]])
    ultima = 5 + len(cons.linhas)
    # totais por componente e gráfico
    r0 = ultima + 3
    ws.cell(r0 - 1, 1, "Alunos com I por disciplina").font = Font(bold=True, size=12)
    rotulos = [("I no último bimestre", "ultimo", "#d62828"), ("I em algum bimestre (acumulado)", "acumulado", "#f4a259"),
               ("I persistente (2+ bimestres)", "persistente", "#6c757d")]
    ws.cell(r0, 1, "").font = NEGRITO
    for j, c in enumerate(cons.componentes, 2):
        x = ws.cell(r0, j, c)
        x.font, x.fill, x.border = NEGRITO, CINZA, BORDA
        x.alignment = Alignment(horizontal="center", wrap_text=True)
    series = []
    for r, (nome, chave, cor) in enumerate(rotulos, 1):
        ws.cell(r0 + r, 1, nome).font = NEGRITO
        for j, v in enumerate(cons.por_componente[chave], 2):
            ws.cell(r0 + r, j, v).alignment = Alignment(horizontal="center")
        series.append(_serie(ws, r0 + r, 2, 1 + len(cons.componentes), nome, cor))
    cats = Reference(ws, min_col=2, max_col=1 + len(cons.componentes), min_row=r0)
    ws.add_chart(_grafico("Alunos com I por disciplina", cats, series, largura=26, altura=10), f"A{r0 + 6}")


def excel(rel):
    wb = Workbook()
    wb.remove(wb.active)
    _aba_resumo(wb, rel)
    _aba_consolidado(wb, rel)
    for b in rel.bimestres:
        _aba_bimestre(wb, rel, b)
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()


# ------------------------------------------------------------------------------------------------ PDF
def pdf(rel, bimestre=None):
    """Relatório em PDF (A4 paisagem): resumo, e para cada bimestre a tabela de menções e os gráficos."""
    from datetime import datetime

    from reportlab.graphics.charts.barcharts import VerticalBarChart
    from reportlab.graphics.charts.legends import Legend
    from reportlab.graphics.shapes import Drawing, String
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (BaseDocTemplate, Frame, KeepTogether, PageBreak, PageTemplate, Paragraph,
                                    Spacer, Table, TableStyle)

    est = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=est["Heading1"], fontSize=16, spaceAfter=2, textColor=colors.HexColor("#7a1f2b"))
    h2 = ParagraphStyle("h2", parent=est["Heading2"], fontSize=12, spaceBefore=6, spaceAfter=4)
    peq = ParagraphStyle("peq", parent=est["Normal"], fontSize=8, textColor=colors.HexColor("#555555"), leading=10)
    norm = ParagraphStyle("n", parent=est["Normal"], fontSize=9, leading=12)
    W, H = landscape(A4)
    gerado = datetime.now().strftime("%d/%m/%Y %H:%M")
    aviso = "Contém nomes de alunos: uso interno da coordenação." if rel.com_nomes else \
        "Documento sem nomes (só RM), próprio para apresentação a pais e professores."

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(12 * mm, 7 * mm, f"{rel.titulo} · gerado em {gerado} · {aviso}")
        canvas.drawRightString(W - 12 * mm, 7 * mm, f"Página {doc.page}")
        canvas.restoreState()

    saida = BytesIO()
    doc = BaseDocTemplate(saida, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                          topMargin=12 * mm, bottomMargin=13 * mm, title=f"Acompanhamento de menções – {rel.titulo}",
                          author="Plataforma da Coordenação")
    doc.addPageTemplates([PageTemplate(id="p", frames=[Frame(12 * mm, 13 * mm, W - 24 * mm, H - 25 * mm, id="f",
                                                              leftPadding=0, rightPadding=0, topPadding=0,
                                                              bottomPadding=0)], onPage=rodape)])
    util = W - 24 * mm

    def cor(h):
        return colors.HexColor(h if h.startswith("#") else "#" + h)

    def barras(titulo, cats, series, nomes_series=None, largura=util / 2 - 4 * mm, altura=62 * mm, cores=None,
               rotulos=True):
        d = Drawing(largura, altura)
        d.add(String(largura / 2, altura - 9, titulo, textAnchor="middle", fontName="Helvetica-Bold", fontSize=9))
        g = VerticalBarChart()
        g.x, g.y, g.width, g.height = 24, 26 if nomes_series else 18, largura - 34, altura - 52 + (0 if nomes_series else 14)
        g.data = series
        g.categoryAxis.categoryNames = cats
        g.categoryAxis.labels.fontSize = 6.5
        g.categoryAxis.labels.angle = 0
        g.valueAxis.valueMin = 0
        g.valueAxis.labels.fontSize = 7
        g.valueAxis.visibleGrid = True
        g.valueAxis.gridStrokeColor = colors.HexColor("#e5e5e5")
        topo = max([v or 0 for s in series for v in s] + [1])
        g.valueAxis.valueMax = topo + max(1, round(topo * 0.15))
        g.valueAxis.valueStep = max(1, round(g.valueAxis.valueMax / 6))
        g.groupSpacing = 4
        g.barSpacing = 0.5
        g.bars.strokeColor = None
        for i in range(len(series)):
            g.bars[i].fillColor = cor((cores or ["#d62828"])[i])
        if rotulos:
            g.barLabelFormat = "%d"
            g.barLabels.fontSize = 6
            g.barLabels.nudge = 5
            g.barLabels.boxAnchor = "s"
        d.add(g)
        if nomes_series:
            lg = Legend()
            lg.x, lg.y, lg.alignment = largura / 2 - 120, 12, "right"
            lg.fontSize, lg.columnMaximum, lg.deltax = 7, 1, 60
            lg.colorNamePairs = [(cor(c), n) for c, n in zip(cores, nomes_series)]
            d.add(lg)
        return d

    def tabela_resumo():
        dados = [["Bimestre", "Alunos avaliados", "Total de I", "1–3 I (risco de PP)", "4+ I (risco de reprovação)",
                  "Sem I", "Freq. média (atual)"]]
        for e in rel.evolucao:
            dados.append([f"{e['bimestre']}º", e["avaliados"], e["total_i"], e["pp"], e["reprovacao"], e["sem_i"],
                          "–" if e["media_freq"] is None else f"{e['media_freq']}%".replace(".", ",")])
        t = Table(dados, repeatRows=1)
        t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 8), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 8),
                               ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#d3d3d3")),
                               ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
                               ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                               ("TEXTCOLOR", (4, 1), (4, -1), colors.HexColor("#b02a37"))]))
        return t

    historia = []
    bims = [b for b in rel.bimestres if bimestre is None or b.numero == bimestre] or rel.bimestres
    historia += [Paragraph(f"Acompanhamento de menções", h1), Paragraph(rel.titulo, norm),
                 Paragraph(f"Regra: {REGRA}", peq), Spacer(1, 4 * mm)]
    if not rel.bimestres:
        historia.append(Paragraph("Nenhuma menção importada para esta turma.", norm))
    else:
        historia += [tabela_resumo(), Spacer(1, 4 * mm)]
        metade = util / 2 - 4 * mm
        g1 = barras("Alunos em risco por bimestre", [f"{e['bimestre']}º bim" for e in rel.evolucao],
                    [[e["pp"] for e in rel.evolucao], [e["reprovacao"] for e in rel.evolucao]],
                    ["1–3 I (risco de PP)", "4+ I (risco de reprovação)"], cores=["#f4a259", "#d62828"], largura=metade)
        evo = rel.evolucao_por_componente
        paleta = ["#9ecae1", "#4292c6", "#08519c", "#08306b"]
        g2 = barras("Total de I por disciplina, bimestre a bimestre", evo["componentes"],
                    [s["valores"] for s in evo["series"]], [f"{s['bimestre']}º bimestre" for s in evo["series"]],
                    cores=paleta[:len(evo["series"])], largura=metade, rotulos=False)
        historia.append(Table([[g1, g2]], colWidths=[util / 2, util / 2]))
    for b in bims:
        historia.append(PageBreak())
        historia += [Paragraph(f"{b.numero}º bimestre", h1), Paragraph(f"{rel.titulo}", norm), Spacer(1, 2 * mm)]
        nomes = rel.com_nomes
        cab = ["RM"] + (["Nome"] if nomes else []) + b.componentes + ["Total I", "FREQ %", "Situação"]
        dados = [cab]
        estilo = [("FONT", (0, 0), (-1, -1), "Helvetica", 6.8), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 6.8),
                  ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#d3d3d3")),
                  ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#999999")),
                  ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                  ("LEADING", (0, 0), (-1, -1), 7.6), ("TOPPADDING", (0, 0), (-1, -1), 1.1),
                  ("BOTTOMPADDING", (0, 0), (-1, -1), 1.3)]
        c0 = 1 + nomes
        for i, l in enumerate(b.linhas, 1):
            dados.append([l["rm"]] + ([l["nome"][:30]] if nomes else []) + l["valores"] +
                         [l["total_i"], "–" if l["freq"] is None else f"{l['freq']:.2f}".replace(".", ","),
                          l["situacao"]])
            for j, v in enumerate(l["valores"], c0):
                if v in COR_FUNDO:
                    estilo.append(("BACKGROUND", (j, i), (j, i), cor(COR_FUNDO[v])))
                    if v == "I":
                        estilo += [("TEXTCOLOR", (j, i), (j, i), colors.HexColor("#9C0006")),
                                   ("FONT", (j, i), (j, i), "Helvetica-Bold", 6.8)]
            fim = c0 + len(b.componentes)
            if l["total_i"] >= 4:
                estilo += [("TEXTCOLOR", (fim, i), (fim, i), colors.HexColor("#b02a37")),
                           ("TEXTCOLOR", (fim + 2, i), (fim + 2, i), colors.HexColor("#b02a37")),
                           ("FONT", (fim + 2, i), (fim + 2, i), "Helvetica-Bold", 6.8)]
            if l["freq"] is not None and l["freq"] < 75:
                estilo.append(("TEXTCOLOR", (fim + 1, i), (fim + 1, i), colors.HexColor("#b02a37")))
        for k, v in enumerate(VALORES, 1):
            dados.append([f"Total de {v}"] + ([""] if nomes else []) + b.contagem[v] + ["", "", ""])
            estilo += [("BACKGROUND", (0, len(b.linhas) + k), (-1, len(b.linhas) + k), cor(COR_FUNDO[v])),
                       ("FONT", (0, len(b.linhas) + k), (-1, len(b.linhas) + k), "Helvetica-Bold", 6.8)]
        larg = ([22 * mm] if not nomes else [14 * mm, 40 * mm]) + [(util - (62 * mm if nomes else 44 * mm) - 40 * mm) / max(1, len(b.componentes))] * len(b.componentes) + [11 * mm, 13 * mm, 26 * mm]
        t = Table(dados, colWidths=larg, repeatRows=1)
        t.setStyle(TableStyle(estilo))
        historia += [t, PageBreak()]
        k = b.kpis
        historia += [Paragraph(f"{b.numero}º bimestre: gráficos por disciplina", h1)]
        cats = b.componentes
        meia = util / 2 - 4 * mm
        ga = barras(f"Total de I por disciplina ({b.numero}º bim)", cats, [b.contagem["I"]], cores=["#d62828"], largura=meia)
        gb = barras(f"Menções por disciplina ({b.numero}º bim)", cats, [b.contagem[v] for v in VALORES],
                    [NOMES_VALOR[v] for v in VALORES], cores=[COR_VALOR[v] for v in VALORES], largura=meia, altura=70 * mm)
        gc = barras("Alunos por quantidade de I", ["0", "1", "2", "3", "4+"], [list(b.distribuicao.values())],
                    cores=["#6c757d"], largura=meia)
        resumo = Table([["Alunos avaliados", k["avaliados"]], ["Matriculados (ativos)", k["ativos"]],
                        ["Com 1 a 3 I (risco de PP)", k["pp"]], ["Com 4 ou mais I (risco de reprovação)", k["reprovacao"]],
                        ["Sem I", k["sem_i"]], ["Total de I na turma", k["total_i"]]], colWidths=[meia - 20 * mm, 20 * mm])
        resumo.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 9), ("FONT", (1, 0), (1, -1), "Helvetica-Bold", 10),
                                    ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#cccccc")),
                                    ("TEXTCOLOR", (1, 3), (1, 3), colors.HexColor("#b02a37"))]))
        acomp = Paragraph("<b>Em acompanhamento (1 ou mais I):</b> " + (", ".join(b.em_acompanhamento) or "nenhum"), peq)
        transf = Paragraph("<b>Transferências / inativos:</b> " + (", ".join(b.transferidos) or "nenhum"), peq)
        historia.append(Table([[ga, gb], [gc, [resumo, Spacer(1, 2 * mm), acomp, Spacer(1, 1 * mm), transf]]],
                              colWidths=[util / 2, util / 2], style=[("VALIGN", (0, 0), (-1, -1), "TOP")]))
    cons = rel.consolidado if bimestre is None else None
    if cons:
        historia += [PageBreak(), Paragraph("Consolidado do ano", h1), Paragraph(rel.titulo, norm),
                     Paragraph(REGRA_CONSOLIDADO, peq), Spacer(1, 3 * mm)]
        k = cons.kpis
        historia.append(Paragraph(
            f"<b>Risco de PP:</b> {k['hoje_pp']} hoje / {k['cons_pp']} acumulado &nbsp;·&nbsp; "
            f"<b>Risco de reprovação:</b> {k['hoje_rep']} hoje / {k['cons_rep']} acumulado &nbsp;·&nbsp; "
            f"<b>I persistente:</b> {k['persistentes']} &nbsp;·&nbsp; piorou {k['piorou']}, melhorou {k['melhorou']}", norm))
        historia.append(Spacer(1, 3 * mm))
        meia = util / 2 - 4 * mm
        gc = barras("Alunos com I por disciplina", cons.componentes,
                    [cons.por_componente["ultimo"], cons.por_componente["acumulado"], cons.por_componente["persistente"]],
                    ["I no último bimestre", "I em algum bimestre", "I persistente (2+)"],
                    cores=["#d62828", "#f4a259", "#6c757d"], largura=util, rotulos=True)
        historia += [gc, PageBreak(), Paragraph("Consolidado do ano: cada aluno", h1), Spacer(1, 2 * mm)]
        nomes = rel.com_nomes
        cab = ["RM"] + (["Nome"] if nomes else []) + [f"I {n}º" for n in cons.bimestres] + [
            "Tendência", "Hoje", "Acum.", "Componentes com I (acumulado)", "Situação consolidada", "Persistente em"]
        dados = [cab]
        estilo = [("FONT", (0, 0), (-1, -1), "Helvetica", 6.6), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 6.6),
                  ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#d3d3d3")),
                  ("GRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#999999")),
                  ("ALIGN", (0, 0), (-1, -1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE")]
        pq = ParagraphStyle("pq", parent=norm, fontSize=6.3, leading=7.4, alignment=0)
        tend = {"piorou": "piorou", "melhorou": "melhorou", "igual": "igual", "": ""}
        nb = len(cons.bimestres)
        for i, l in enumerate(cons.linhas, 1):
            dados.append([l["rm"]] + ([l["nome"][:28]] if nomes else []) +
                         ["–" if v is None else v for v in l["i_por_bim"]] +
                         [tend[l["tendencia"]], l["situacao_hoje"], len(l["acumulado"]),
                          Paragraph(", ".join(l["acumulado"]) or "–", pq), l["situacao_cons"],
                          Paragraph(", ".join(l["persistentes"]) or "–", pq)])
            if l["nivel_cons"] in ("pp", "reprovacao"):
                c_ = colors.HexColor("#F8D7DA" if l["nivel_cons"] == "reprovacao" else "#FFF3CD")
                estilo.append(("BACKGROUND", (-2, i), (-2, i), c_))
            if l["tendencia"] == "piorou":
                estilo.append(("TEXTCOLOR", (1 + nomes + nb, i), (1 + nomes + nb, i), colors.HexColor("#b02a37")))
        fixas = [20 * mm] + ([38 * mm] if nomes else []) + [11 * mm] * nb + [16 * mm, 27 * mm, 10 * mm]
        resto = util - sum(fixas) - 30 * mm
        t = Table(dados, repeatRows=1, colWidths=fixas + [resto * 0.6, 30 * mm, resto * 0.4])
        t.setStyle(TableStyle(estilo))
        historia.append(t)
    doc.build(historia)
    return saida.getvalue()
