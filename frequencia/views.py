from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.html import format_html

from buscaativa.mensagens import contatos_whatsapp, texto_padrao
from escola.acesso import cursos_gerenciaveis, pode_criar_curso, pode_importar
from escola.views import alertas_abertos

from . import nsa
from .forms import ImportarForm
from .models import Importacao
from .servicos import CursoNaoCadastrado, importar
from mencoes import leitor_lista, leitor_pdf
from mencoes.leitor_pdf import PdfIlegivel
from mencoes.models import ImportacaoMencoes, Mencao
from mencoes import resumo as resumo_nsa
from mencoes.servicos import ImportacaoInvalida, bimestre_do_nome, conferir_resumo, importar_pdf, importar_resumo

TAMANHO_MAXIMO = 25 * 1024 * 1024


def _limite(request, permitidos):
    """Coordenador aprovado importa qualquer curso (o NSA só exporta os que ele coordena) e é vinculado a ele."""
    amplo = request.user.is_superuser or pode_criar_curso(request.user)
    return (None if amplo else permitidos), (amplo and not request.user.is_superuser)


def _importar_mencoes(request, arq, bimestre, permitidos, conteudo=None, lista=False):
    if lista:
        try:
            _, bim = leitor_lista.ler(conteudo)
        except PdfIlegivel as e:
            messages.error(request, f"{arq.name}: {e}")
            return
    else:
        bim = bimestre or bimestre_do_nome(arq.name)
    if not bim:
        messages.error(request, f"{arq.name}: não deu para saber o bimestre pelo nome do arquivo. "
                                "Escolha o bimestre na lista e envie de novo.")
        return
    try:
        conteudo = conteudo if conteudo is not None else arq.read()
        imp, repetido = importar_pdf(
            conteudo, arq.name, request.user, bim,
            cursos_permitidos=_limite(request, permitidos)[0], vincular=_limite(request, permitidos)[1],
            leitor=(lambda c: leitor_lista.ler(c)[0]) if lista else leitor_pdf.ler)
    except (ImportacaoInvalida, PdfIlegivel, CursoNaoCadastrado, PermissionError) as e:
        messages.error(request, f"{arq.name}: {e}")
        return
    if repetido:
        messages.info(request, format_html(
            '{}: este PDF já tinha sido importado ({}º bim). <a href="{}">Ver detalhes da importação</a>.',
            arq.name, imp.bimestre, reverse("detalhe_importacao_mencoes", args=[imp.pk])))
        return
    texto = f"{arq.name}: menções do {imp.bimestre}º bimestre de {imp.turma.rotulo} ({imp.alunos} alunos) importadas."
    if getattr(imp, "substituidas", 0):
        texto += (f" Havia {imp.substituidas} menções de uma importação anterior: "
                  + (f"{imp.divergentes} eram diferentes e foram corrigidas pela lista." if imp.divergentes
                     else "todas iguais."))
    if imp.precisa_atencao:
        messages.warning(request, format_html(
            '{} <strong>Algo precisa de conferência:</strong> <a href="{}">clique aqui para ver o que faltou</a>.',
            texto, reverse("detalhe_importacao_mencoes", args=[imp.pk])))
    else:
        messages.success(request, texto)


def _importar_resumo(request, arq, conteudo, permitidos):
    try:
        limite, vinc = _limite(request, permitidos)
        afetados = importar_resumo(conteudo, arq.name, request.user, cursos_permitidos=limite, vincular=vinc)
    except (resumo_nsa.FormatoInvalido, ImportacaoInvalida, CursoNaoCadastrado, PermissionError) as e:
        messages.error(request, f"{arq.name}: {e}")
        return
    for turma, ano, bim in afetados:
        comp = conferir_resumo(turma, ano, bim)
        link = reverse("conferencia_mencoes", args=[turma.pk, bim])
        tem_pdf = Mencao.objects.filter(aluno__turma=turma, ano_letivo=ano, bimestre=bim).exists()
        if tem_pdf and comp and comp.divergentes:
            messages.warning(request, format_html(
                '{}: totais do {}º bim de {} importados, mas <strong>{} componente(s) diferem do PDF</strong>. '
                '<a href="{}">Ver a conferência</a>.', arq.name, bim, turma.rotulo, len(comp.divergentes), link))
        elif tem_pdf:
            messages.success(request, format_html(
                '{}: totais do {}º bim de {} importados e <strong>batem com o PDF</strong>. <a href="{}">Ver</a>.',
                arq.name, bim, turma.rotulo, link))
        else:
            messages.success(request, format_html(
                '{}: totais do {}º bim de {} importados. Importe o PDF para cruzar com os alunos. <a href="{}">Ver</a>.',
                arq.name, bim, turma.rotulo, link))


def importar_view(request):
    permitidos = cursos_gerenciaveis(request.user)
    if not pode_importar(request.user):
        raise PermissionDenied("Apenas coordenadores podem importar dados.")
    criar = pode_criar_curso(request.user)
    if request.method == "POST":
        form = ImportarForm(request.POST, request.FILES)
        if form.is_valid():
            for arq in form.cleaned_data["arquivos"]:
                if arq.size > TAMANHO_MAXIMO:
                    messages.error(request, f"{arq.name}: arquivo grande demais.")
                    continue
                if arq.name.lower().endswith(".pdf"):
                    _importar_mencoes(request, arq, form.cleaned_data.get("bimestre"), permitidos)
                    continue
                conteudo = arq.read()
                if leitor_lista.e_lista(conteudo):
                    _importar_mencoes(request, arq, None, permitidos, conteudo=conteudo, lista=True)
                    continue
                if resumo_nsa.e_resumo(conteudo):
                    _importar_resumo(request, arq, conteudo, permitidos)
                    continue
                try:
                    imp, repetido = importar(
                        conteudo, arq.name, request.user,
                        cursos_permitidos=_limite(request, permitidos)[0], criar_curso=criar,
                        vincular=_limite(request, permitidos)[1],
                    )
                except (nsa.FormatoInvalido, CursoNaoCadastrado, PermissionError) as e:
                    messages.error(request, f"{arq.name}: {e}")
                    continue
                if repetido:
                    messages.info(request, f"{arq.name}: este arquivo já tinha sido importado.")
                else:
                    messages.success(
                        request, f"{arq.name}: {imp.get_tipo_display()} de {imp.turma} "
                                 f"({imp.alunos} alunos) importada.")
            return redirect("importar")
    else:
        form = ImportarForm()
    recentes = Importacao.objects.filter(turma__curso__in=permitidos).select_related("turma__curso", "importado_por")[:20]
    recentes_mencoes = (ImportacaoMencoes.objects.filter(turma__curso__in=permitidos)
                        .select_related("turma__curso")[:20])
    return render(request, "frequencia/importar.html",
                  {"form": form, "recentes": recentes, "recentes_mencoes": recentes_mencoes})


PESO_RISCO = {"reprovacao": 2, "pp": 1}


def alertas_view(request):
    """Uma linha por aluno, juntando faltas e menções, para decidir e contatar a família de uma vez."""
    lista = (alertas_abertos(request.user)
             .select_related("aluno__risco_mencoes")
             .prefetch_related("aluno__contatos_familia", "aluno__alertas")
             .order_by("criado_em"))
    curso = request.GET.get("curso")
    if curso:
        lista = lista.filter(aluno__turma__curso_id=curso)
    filtro = request.GET.get("filtro", "")
    por_aluno = {}
    for alerta in lista:
        item = por_aluno.setdefault(alerta.aluno_id, {"aluno": alerta.aluno, "alertas": []})
        item["alertas"].append(alerta)
    itens = []
    for item in por_aluno.values():
        a = item["aluno"]
        tipos = {al.tipo for al in item["alertas"]}
        risco = getattr(a, "risco_mencoes", None) if hasattr(a, "risco_mencoes") else None
        freq = getattr(a, "frequencia", None)
        nivel = risco.nivel if risco and "mencoes" in tipos else ""
        if filtro == "faltas" and not tipos & {"frequencia", "consecutivas"}:
            continue
        if filtro == "mencoes" and "mencoes" not in tipos:
            continue
        if filtro == "reprovacao" and nivel != "reprovacao":
            continue
        links = [c for c in contatos_whatsapp(a, texto_padrao(a)) if c["whatsapp"]]
        atrasado = any(al.atrasado for al in item["alertas"])
        feito = all(al.tem_contato for al in item["alertas"])
        faltas = bool(tipos & {"frequencia", "consecutivas"})
        prioridade = (PESO_RISCO.get(nivel, 0) + (2 if freq and freq.percentual < 75 else 1 if faltas else 0)
                      + (1 if faltas and nivel else 0))
        itens.append({"aluno": a, "alertas": item["alertas"], "freq": freq, "risco": risco if nivel else None,
                      "nivel": nivel, "faltas": faltas, "atrasado": atrasado, "feito": feito,
                      "desde": min(al.criado_em for al in item["alertas"]), "prioridade": prioridade,
                      "whatsapp": links[0]["whatsapp"] if links else "", "n_contatos": len(links)})
    itens.sort(key=lambda i: (-i["prioridade"], not i["atrasado"],
                              -(i["risco"].quantidade_i if i["risco"] else 0),
                              i["freq"].percentual if i["freq"] else 100))
    return render(request, "frequencia/alertas.html", {
        "itens": itens, "filtro": filtro, "curso": curso or "",
        "n_reprovacao": sum(1 for i in itens if i["nivel"] == "reprovacao"),
        "n_pp": sum(1 for i in itens if i["nivel"] == "pp"),
        "n_faltas": sum(1 for i in itens if i["faltas"]),
    })
