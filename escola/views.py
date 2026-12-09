from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db.models import Avg, Count, Exists, Max, OuterRef, Q, Sum
from django.shortcuts import get_object_or_404, render
from django.utils import timezone

from buscaativa.forms import ContatoForm
from buscaativa.mensagens import contatos_whatsapp, link_email, texto_padrao

from .contatos import ContatoResponsavelForm
from buscaativa.models import Contato
from frequencia.models import Alerta, FaltaDiaria
from mencoes.models import RiscoMencoes
from mencoes.views import tabela_aluno

from .acesso import alunos_visiveis, cursos_gerenciaveis, cursos_visiveis, turmas_visiveis
from .models import Aluno, registrar


def alertas_abertos(user):
    prazo = timezone.now() - timedelta(hours=settings.PRAZO_BUSCA_ATIVA_HORAS)
    contato_depois = Contato.objects.filter(aluno=OuterRef("aluno"), data__gte=OuterRef("criado_em"))
    return (
        Alerta.objects.filter(resolvido_em__isnull=True, aluno__in=alunos_visiveis(user))
        .select_related("aluno__turma__curso", "aluno__frequencia")
        .annotate(tem_contato=Exists(contato_depois))
        .annotate(atrasado=Q(criado_em__lt=prazo) & ~Q(tem_contato=True))
    )


def painel(request):
    minimo = Decimal(str(settings.ALERTA_FREQUENCIA_MINIMA))
    abertos = alertas_abertos(request.user)
    cursos = []
    for curso in cursos_visiveis(request.user):
        # Ano letivo dos dados mais recentes (o "Ano" do NSA é o de ingresso da turma).
        ano = curso.turmas.exclude(ano_letivo=None).order_by("-ano_letivo").values_list("ano_letivo", flat=True).first()
        ativos = Aluno.objects.filter(turma__curso=curso, turma__ano_letivo=ano)
        matriculados = ativos.count()
        ativos = ativos.filter(situacao=Aluno.Situacao.ATIVO)
        n_ativos = ativos.count()
        com_freq = ativos.filter(frequencia__isnull=False)
        media = com_freq.aggregate(m=Avg("frequencia__percentual"))["m"]
        acima = com_freq.filter(frequencia__percentual__gte=minimo).count()
        turmas = (
            curso.turmas.filter(ano_letivo=ano).order_by("serie", "nome")
            .annotate(
                n=Count("alunos", filter=Q(alunos__situacao=Aluno.Situacao.ATIVO)),
                media=Avg("alunos__frequencia__percentual", filter=Q(alunos__situacao=Aluno.Situacao.ATIVO)),
                abaixo=Count("alunos", filter=Q(alunos__situacao=Aluno.Situacao.ATIVO,
                                                alunos__frequencia__percentual__lt=minimo)),
                pp=Count("alunos", filter=Q(alunos__situacao=Aluno.Situacao.ATIVO,
                                            alunos__risco_mencoes__nivel=RiscoMencoes.Nivel.PP)),
                reprovacao=Count("alunos", filter=Q(alunos__situacao=Aluno.Situacao.ATIVO,
                                                    alunos__risco_mencoes__nivel=RiscoMencoes.Nivel.REPROVACAO)),
                bim_mencoes=Max("alunos__risco_mencoes__bimestre"),
            )
        )
        riscos = RiscoMencoes.objects.filter(aluno__in=ativos, ano_letivo=ano)
        bim = riscos.aggregate(b=Max("bimestre"))["b"]
        cursos.append({
            "curso": curso,
            "ano": ano,
            "matriculados": matriculados,
            "ativos": n_ativos,
            "permanencia": round(100 * n_ativos / matriculados, 1) if matriculados else None,
            "media": media,
            "pct_acima": round(100 * acima / com_freq.count(), 1) if com_freq.count() else None,
            "abaixo": com_freq.count() - acima,
            "alertas": abertos.filter(aluno__turma__curso=curso).count(),
            "atrasados": abertos.filter(aluno__turma__curso=curso, atrasado=True).count(),
            "turmas": turmas,
            "mencoes_bim": bim,
            "avaliados": riscos.count(),
            "com_i": riscos.exclude(nivel=RiscoMencoes.Nivel.OK).count(),
            "pp": riscos.filter(nivel=RiscoMencoes.Nivel.PP).count(),
            "reprovacao": riscos.filter(nivel=RiscoMencoes.Nivel.REPROVACAO).count(),
            "total_i": riscos.aggregate(t=Sum("quantidade_i"))["t"] or 0,
        })
    return render(request, "escola/painel.html", {
        "cursos": cursos, "minimo": minimo, "pode_importar": cursos_gerenciaveis(request.user).exists(),
    })


def turma(request, pk):
    t = get_object_or_404(turmas_visiveis(request.user).select_related("curso"), pk=pk)
    alunos = (
        t.alunos.select_related("frequencia", "risco_mencoes")
        .annotate(alertas_abertos=Count("alertas", filter=Q(alertas__resolvido_em__isnull=True)))
        .order_by("situacao", "frequencia__percentual", "nome")
    )
    faixas = {"< 75%": 0, "75–80%": 0, "80–90%": 0, "≥ 90%": 0}
    for a in alunos:
        f = getattr(a, "frequencia", None)
        if a.situacao != Aluno.Situacao.ATIVO or f is None:
            continue
        p = f.percentual
        chave = "< 75%" if p < 75 else "75–80%" if p < 80 else "80–90%" if p < 90 else "≥ 90%"
        faixas[chave] += 1
    registrar(request.user, "consulta turma", detalhe=str(t))
    return render(request, "escola/turma.html", {
        "turma": t, "alunos": alunos, "faixas": faixas, "minimo": settings.ALERTA_FREQUENCIA_MINIMA,
        "ultima": t.importacoes.first(),
        "ultima_mencoes": t.importacoes_mencoes.order_by("-ano_letivo", "-bimestre").first(),
    })


def aluno(request, pk):
    a = get_object_or_404(alunos_visiveis(request.user).select_related("turma__curso"), pk=pk)
    alerta = a.alertas.filter(resolvido_em__isnull=True).order_by("criado_em").first()
    texto = texto_padrao(a, alerta)
    risco = getattr(a, "risco_mencoes", None)
    ultimos = FaltaDiaria.objects.filter(aluno=a).order_by("-data").values_list("data", flat=True).distinct()[:20]
    dias = []
    for d in sorted(set(ultimos), reverse=True)[:15]:
        regs = list(FaltaDiaria.objects.filter(aluno=a, data=d).order_by("componente"))
        dias.append({"data": d, "faltas": sum(r.faltas for r in regs), "aulas_com_registro": len(regs),
                     "ausente": all(r.faltas > 0 for r in regs), "componentes": [r for r in regs if r.faltas]})
    registrar(request.user, "consulta aluno", aluno=a)
    return render(request, "escola/aluno.html", {
        "aluno": a,
        "freq": getattr(a, "frequencia", None),
        "componentes": a.frequencia_componentes.all(),
        "alertas": a.alertas.all()[:10],
        "contatos": a.contatos.select_related("registrado_por")[:20],
        "dias": dias,
        "form": ContatoForm(),
        "texto": texto,
        "familia": [dict(item, form=ContatoResponsavelForm(instance=item["contato"], auto_id=f"c{item['contato'].pk}_%s"))
                    if item["contato"] else item for item in contatos_whatsapp(a, texto)],
        "form_familia": ContatoResponsavelForm(),
        "email": link_email(a.email_responsavel, texto),
        "minimo": settings.ALERTA_FREQUENCIA_MINIMA,
        "risco": risco,
        "mencoes": tabela_aluno(a),
    })
