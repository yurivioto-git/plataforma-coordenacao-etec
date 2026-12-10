from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST

from escola.acesso import alunos_visiveis
from escola.arquivo import exigir_aberta
from escola.models import registrar

from .forms import ContatoForm


@require_POST
def registrar_contato(request, aluno_id):
    aluno = get_object_or_404(alunos_visiveis(request.user), pk=aluno_id)
    exigir_aberta(aluno.turma)
    form = ContatoForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Confira os campos do contato: " + "; ".join(
            f"{k}: {', '.join(v)}" for k, v in form.errors.items()))
        return redirect("aluno", pk=aluno.pk)
    contato = form.save(commit=False)
    contato.aluno = aluno
    contato.registrado_por = request.user
    contato.alerta = aluno.alertas.filter(resolvido_em__isnull=True).order_by("criado_em").first()
    contato.save()
    if contato.resolver_alerta:
        aluno.alertas.filter(resolvido_em__isnull=True).update(resolvido_em=timezone.now())
    registrar(request.user, "Busca Ativa registrada", aluno=aluno, detalhe=contato.get_resultado_display())
    messages.success(request, "Contato registrado.")
    return redirect("aluno", pk=aluno.pk)


def evidencia(request):
    """Relatório de evidência da Busca Ativa: tela, PDF ou Excel."""
    from datetime import date

    from django.http import HttpResponse
    from django.shortcuts import render

    from escola.acesso import cursos_visiveis, turmas_visiveis
    from . import evidencia as ev_mod

    cursos = list(cursos_visiveis(request.user))
    contexto = {"cursos": cursos, "turmas": turmas_visiveis(request.user).select_related("curso").order_by(
        "curso__nome", "-ano_letivo", "serie", "nome")}
    g = request.GET
    hoje = timezone.localdate()
    contexto["inicio"] = g.get("inicio") or date(hoje.year, 1, 1).isoformat()
    contexto["fim"] = g.get("fim") or hoje.isoformat()
    contexto["curso_sel"] = g.get("curso", "")
    contexto["turma_sel"] = g.get("turma", "")
    contexto["nomes"] = g.get("nomes") == "1"
    if not g.get("curso"):
        return render(request, "buscaativa/evidencia.html", contexto)
    try:
        curso = next(c for c in cursos if str(c.pk) == g["curso"])
        inicio, fim = date.fromisoformat(contexto["inicio"]), date.fromisoformat(contexto["fim"])
        turma = turmas_visiveis(request.user).get(pk=g["turma"], curso=curso) if g.get("turma") else None
    except (StopIteration, ValueError, Exception) as e:  # noqa: BLE001
        messages.error(request, "Confira o curso, a turma e as datas.")
        return render(request, "buscaativa/evidencia.html", contexto)
    if inicio > fim:
        messages.error(request, "A data inicial é depois da final.")
        return render(request, "buscaativa/evidencia.html", contexto)
    ev = ev_mod.coletar(request.user, curso, inicio, fim, turma, nomes=contexto["nomes"])
    formato = g.get("formato", "tela")
    registrar(request.user, "relatório de evidência da Busca Ativa",
              detalhe=f"{curso.nome} · {inicio:%d/%m/%Y} a {fim:%d/%m/%Y} · {formato}" + (" · com nomes" if ev["nomes"] else ""))
    base = f"evidencia-busca-ativa-{inicio:%Y%m%d}-{fim:%Y%m%d}" + ("-interno" if ev["nomes"] else "")
    if formato == "pdf":
        r = HttpResponse(ev_mod.pdf(ev), content_type="application/pdf")
        r["Content-Disposition"] = f'attachment; filename="{base}.pdf"'
        return r
    if formato == "xlsx":
        r = HttpResponse(ev_mod.excel(ev), content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        r["Content-Disposition"] = f'attachment; filename="{base}.xlsx"'
        return r
    contexto.update({"ev": ev, "titulo": ev_mod.titulo(ev), "horas": ev_mod.horas})
    for it in ev["itens"]:
        for x in it["alertas"]:
            x["horas"] = ev_mod.horas(x["espera"])
    return render(request, "buscaativa/evidencia.html", contexto)
