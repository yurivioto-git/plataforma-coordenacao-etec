"""Relatório de evidência da Busca Ativa (para anexar ao Relatório de Coordenação)."""
from collections import Counter
from datetime import datetime, time, timedelta
from io import BytesIO

from django.conf import settings
from django.db.models import Q
from django.utils import timezone

from escola.acesso import alunos_visiveis
from frequencia.models import Alerta

from .models import Contato

AVISO_NOMES = "Contém nomes e anotações sobre alunos e famílias: uso interno da coordenação (LGPD). Não anexar a documentos públicos."
AVISO_RM = "Versão sem nomes (somente RM) e sem anotações livres, própria para anexar ao relatório."


def _dt(d, fim=False):
    return timezone.make_aware(datetime.combine(d, time.max if fim else time.min))


def coletar(user, curso, inicio, fim, turma=None, nomes=False):
    ini, ult = _dt(inicio), _dt(fim, True)
    alunos = alunos_visiveis(user).filter(turma__curso=curso)
    if turma:
        alunos = alunos.filter(turma=turma)
    alertas = Alerta.objects.filter(aluno__in=alunos).filter(
        Q(criado_em__range=(ini, ult)) | Q(aluno__contatos__data__range=(ini, ult))).distinct()
    contatos = Contato.objects.filter(aluno__in=alunos, data__range=(ini, ult)).select_related("registrado_por")
    ids = set(alertas.values_list("aluno_id", flat=True)) | set(contatos.values_list("aluno_id", flat=True))
    prazo = timedelta(hours=settings.PRAZO_BUSCA_ATIVA_HORAS)
    itens = []
    todos_alertas = []
    for a in alunos.filter(pk__in=ids).select_related("turma", "frequencia", "risco_mencoes").order_by(
            "turma__serie", "turma__nome", "nome"):
        cs = sorted([c for c in contatos if c.aluno_id == a.pk], key=lambda c: c.data)
        als = []
        for al in sorted([x for x in alertas if x.aluno_id == a.pk], key=lambda x: x.criado_em):
            primeiro = next((c for c in Contato.objects.filter(aluno=a, data__gte=al.criado_em).order_by("data")[:1]), None)
            espera = (primeiro.data - al.criado_em) if primeiro else None
            als.append({"alerta": al, "primeiro": primeiro, "espera": espera,
                        "no_prazo": bool(primeiro and espera <= prazo), "sem_contato": primeiro is None})
        todos_alertas += als
        f = getattr(a, "frequencia", None)
        r = getattr(a, "risco_mencoes", None)
        itens.append({
            "aluno": a, "rotulo": f"{a.nome} (RM {a.rm})" if nomes else f"RM {a.rm}",
            "turma": a.turma.rotulo, "situacao": a.get_situacao_display(),
            "freq": f"{f.percentual}% ({f.faltas} faltas em {f.aulas} aulas, dados até {f.referencia:%d/%m/%Y})" if f else "sem dados",
            "mencoes": (f"{r.quantidade_i} componente(s) com I no {r.bimestre}º bimestre" if r else "sem dados"),
            "alertas": als, "contatos": cs,
        })
    com_contato = [x for x in todos_alertas if x["primeiro"]]
    resumo = {
        "alunos": len(itens), "alertas": len(todos_alertas), "contatos": contatos.count(),
        "alertas_com_contato": len(com_contato),
        "no_prazo": sum(1 for x in todos_alertas if x["no_prazo"]),
        "sem_contato": sum(1 for x in todos_alertas if x["sem_contato"]),
        "pct_no_prazo": round(100 * sum(1 for x in todos_alertas if x["no_prazo"]) / len(todos_alertas), 1) if todos_alertas else None,
        "encerrados": sum(1 for x in todos_alertas if x["alerta"].resolvido_em),
        "resultados": dict(Counter(c.get_resultado_display() for c in contatos).most_common()),
        "canais": dict(Counter(c.get_canal_display() for c in contatos).most_common()),
        "prazo_horas": settings.PRAZO_BUSCA_ATIVA_HORAS,
    }
    return {"curso": curso, "turma": turma, "inicio": inicio, "fim": fim, "nomes": nomes, "itens": itens,
            "resumo": resumo, "aviso": AVISO_NOMES if nomes else AVISO_RM, "gerado": timezone.localtime()}


def horas(espera):
    if espera is None:
        return "–"
    h = espera.total_seconds() / 3600
    return f"{h:.0f} h" if h < 48 else f"{h / 24:.1f} dias"


def _local(dt):
    return timezone.localtime(dt).strftime("%d/%m/%Y %H:%M") if dt else "–"


def titulo(ev):
    escopo = ev["turma"].rotulo if ev["turma"] else "todas as turmas"
    return f"Relatório de evidência da Busca Ativa – {ev['curso'].nome} ({escopo}) – {ev['inicio']:%d/%m/%Y} a {ev['fim']:%d/%m/%Y}"


def excel(ev):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    ws = wb.active
    ws.title = "Resumo"
    r = ev["resumo"]
    linhas = [
        (titulo(ev),), (ev["aviso"],), (f"Gerado em {ev['gerado']:%d/%m/%Y %H:%M}",), (),
        ("Alunos acompanhados", r["alunos"]), ("Alertas no período", r["alertas"]), ("Contatos registrados", r["contatos"]),
        (f"Alertas com contato em até {r['prazo_horas']} h", r["no_prazo"]),
        ("% de alertas atendidos no prazo", f"{r['pct_no_prazo']}%" if r["pct_no_prazo"] is not None else "–"),
        ("Alertas ainda sem contato", r["sem_contato"]), ("Alertas encerrados", r["encerrados"]), (),
        ("Resultado dos contatos",), *[(k, v) for k, v in r["resultados"].items()], (),
        ("Canais usados",), *[(k, v) for k, v in r["canais"].items()],
    ]
    for l in linhas:
        ws.append(list(l))
    ws["A1"].font = Font(bold=True, size=13)
    ws.column_dimensions["A"].width = 62
    ws.column_dimensions["B"].width = 16

    wa = wb.create_sheet("Alunos")
    cab = ["Aluno", "Turma", "Situação atual", "Frequência", "Menções", "Alertas", "Contatos", "1º contato após o alerta"]
    wa.append(cab)
    for it in ev["itens"]:
        wa.append([it["rotulo"], it["turma"], it["situacao"], it["freq"], it["mencoes"],
                   "; ".join(f"{x['alerta'].get_tipo_display()}: {x['alerta'].detalhe}" for x in it["alertas"]),
                   len(it["contatos"]), "; ".join(horas(x["espera"]) for x in it["alertas"])])

    wc = wb.create_sheet("Linha do tempo")
    cab = ["Aluno", "Data/hora", "Evento", "Canal", "Resultado", "Registrado por"] + (["Com quem falou", "Anotações"] if ev["nomes"] else [])
    wc.append(cab)
    for it in ev["itens"]:
        eventos = [(x["alerta"].criado_em, f"Alerta aberto: {x['alerta'].get_tipo_display()} – {x['alerta'].detalhe}", None) for x in it["alertas"]]
        eventos += [(x["alerta"].resolvido_em, "Alerta encerrado" + (" (automático)" if x["alerta"].resolvido_automaticamente else ""), None)
                    for x in it["alertas"] if x["alerta"].resolvido_em]
        eventos += [(c.data, "Contato", c) for c in it["contatos"]]
        for quando, texto, c in sorted(eventos, key=lambda e: e[0]):
            linha = [it["rotulo"], _local(quando), texto, c.get_canal_display() if c else "", c.get_resultado_display() if c else "",
                     str(c.registrado_por or "") if c else ""]
            if ev["nomes"]:
                linha += [c.com_quem if c else "", c.anotacoes if c else ""]
            wc.append(linha)
    for w, larg in ((wa, [34, 20, 16, 44, 34, 60, 10, 22]), (wc, [34, 17, 60, 16, 28, 22, 24, 50])):
        for i, l in enumerate(larg, 1):
            w.column_dimensions[chr(64 + i)].width = l
        for c in w[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="7A1F2B")
        w.freeze_panes = "A2"
        for row in w.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(wrap_text=True, vertical="top")
    saida = BytesIO()
    wb.save(saida)
    return saida.getvalue()


def pdf(ev):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    from xml.sax.saxutils import escape as esc

    est = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=est["Heading1"], fontSize=14, textColor=colors.HexColor("#7a1f2b"))
    h2 = ParagraphStyle("h2", parent=est["Heading2"], fontSize=11, spaceBefore=8, spaceAfter=3)
    n = ParagraphStyle("n", parent=est["Normal"], fontSize=9, leading=11.5)
    peq = ParagraphStyle("p", parent=n, fontSize=8, textColor=colors.HexColor("#555555"))
    r = ev["resumo"]

    def rodape(canvas, doc):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#666666"))
        canvas.drawString(15 * mm, 8 * mm, f"Gerado em {ev['gerado']:%d/%m/%Y %H:%M} · {ev['aviso']}"[:150])
        canvas.drawRightString(195 * mm, 8 * mm, f"Página {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(BytesIO(), pagesize=A4, leftMargin=15 * mm, rightMargin=15 * mm, topMargin=14 * mm,
                            bottomMargin=16 * mm, title=titulo(ev), author="Plataforma da Coordenação")
    saida = doc.filename
    def tabela(dados, larguras, cab=True):
        t = Table(dados, colWidths=larguras, repeatRows=1 if cab else 0)
        estilo = [("FONTSIZE", (0, 0), (-1, -1), 8), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                  ("GRID", (0, 0), (-1, -1), .25, colors.HexColor("#bbbbbb"))]
        if cab:
            estilo += [("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#7a1f2b")), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white)]
        t.setStyle(TableStyle(estilo))
        return t

    p = lambda t, s=n: Paragraph(esc(str(t)), s)
    el = [p(titulo(ev), h1), p(ev["aviso"], peq), Spacer(1, 4)]
    pct = f"{r['pct_no_prazo']}%" if r["pct_no_prazo"] is not None else "–"
    el += [p("Resumo do período", h2), tabela([
        ["Alunos acompanhados", r["alunos"]], ["Alertas no período", r["alertas"]], ["Contatos registrados", r["contatos"]],
        [f"Alertas com contato em até {r['prazo_horas']} h", f"{r['no_prazo']} ({pct})"],
        ["Alertas ainda sem contato", r["sem_contato"]], ["Alertas encerrados", r["encerrados"]],
        ["Resultados dos contatos", ", ".join(f"{k}: {v}" for k, v in r["resultados"].items()) or "–"],
        ["Canais usados", ", ".join(f"{k}: {v}" for k, v in r["canais"].items()) or "–"],
    ], [70 * mm, 110 * mm], cab=False)]
    el.append(p("Acompanhamento por aluno", h2))
    for it in ev["itens"]:
        bloco = [p(f"{it['rotulo']} · {it['turma']} · {it['situacao']}", ParagraphStyle("b", parent=n, fontName="Helvetica-Bold", spaceBefore=6)),
                 p(f"Situação no momento da emissão: frequência {it['freq']}; menções: {it['mencoes']}.", peq)]
        linhas = [["Data/hora", "Evento", "Resultado / observação"]]
        eventos = [(x["alerta"].criado_em, f"Alerta aberto: {x['alerta'].get_tipo_display()}", x["alerta"].detalhe) for x in it["alertas"]]
        eventos += [(x["alerta"].resolvido_em, "Alerta encerrado", "automático" if x["alerta"].resolvido_automaticamente else "pela coordenação")
                    for x in it["alertas"] if x["alerta"].resolvido_em]
        for c in it["contatos"]:
            obs = c.get_resultado_display()
            if ev["nomes"]:
                obs += (f" · falou com {c.com_quem}" if c.com_quem else "") + (f" · {c.anotacoes}" if c.anotacoes else "")
            eventos.append((c.data, f"Contato por {c.get_canal_display()} ({c.registrado_por or '–'})", obs))
        for quando, ev_txt, obs in sorted(eventos, key=lambda e: e[0]):
            linhas.append([_local(quando), p(ev_txt), p(obs)])
        for x in it["alertas"]:
            linhas.append(["", p("Tempo até o 1º contato"), p("sem contato registrado" if x["sem_contato"] else
                                                             f"{horas(x['espera'])} ({'dentro' if x['no_prazo'] else 'fora'} do prazo de {r['prazo_horas']} h)")])
        el.append(KeepTogether(bloco + [tabela(linhas, [32 * mm, 70 * mm, 78 * mm])]))
    if not ev["itens"]:
        el.append(p("Nenhum alerta ou contato no período selecionado."))
    doc.build(el, onFirstPage=rodape, onLaterPages=rodape)
    return saida.getvalue()
