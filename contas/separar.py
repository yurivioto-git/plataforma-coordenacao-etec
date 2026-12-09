"""Ferramenta do administrador para desfazer mistura de dados entre coordenadores/cursos.

Tudo aqui exige confirmação na tela, é auditado e só mexe em vínculos e em turmas/alunos já existentes."""
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from escola.models import Aluno, Curso, Turma, registrar
from frequencia.models import Importacao
from mencoes.models import ImportacaoMencoes

User = get_user_model()


def _admin(request):
    if not request.user.is_superuser:
        raise PermissionDenied("Apenas o administrador.")


def _candidatos(turma):
    """Para cada usuário (não administrador) que importou faltas nesta turma: alunos sem data de matrícula
    (a Relação diária não traz a matrícula; a Relação de Faltas traz) e quantos alunos a importação dele tinha."""
    saida = []
    por_usuario = {}
    for imp in Importacao.objects.filter(turma=turma, importado_por__isnull=False).select_related("importado_por"):
        por_usuario.setdefault(imp.importado_por, []).append(imp)
    for u, imps in por_usuario.items():
        if u.is_superuser or turma.curso.coordenadores.filter(pk=u.pk).exists():
            continue  # o dono do curso não é “outro coordenador”
        sem = turma.alunos.filter(data_matricula__isnull=True).count()
        saida.append({"usuario": u, "importacoes": imps, "sem_matricula": sem,
                      "esperados": max(i.alunos for i in imps), "total": turma.alunos.count()})
    return saida


def _turma_certa(imp):
    """Turma equivalente (mesmo ano/série/nome) num curso que o importador coordena."""
    u = imp.importado_por
    return Turma.objects.filter(curso__coordenadores=u, ano=imp.turma.ano, serie=imp.turma.serie,
                                nome=imp.turma.nome).first()


def _fora_do_lugar():
    """Importações feitas por quem NÃO coordena o curso da turma em que elas estão, mas que tem turma equivalente
    num curso que coordena (ex.: movida por engano junto com os alunos de outro coordenador)."""
    achadas = []
    for imp in Importacao.objects.filter(importado_por__isnull=False, importado_por__is_superuser=False
                                         ).select_related("turma__curso", "importado_por"):
        if imp.turma.curso.coordenadores.filter(pk=imp.importado_por_id).exists():
            continue
        certa = _turma_certa(imp)
        if certa:
            achadas.append({"imp": imp, "turma_certa": certa})
    return achadas


@require_POST
def devolver_importacao(request, imp_id):
    _admin(request)
    imp = get_object_or_404(Importacao, pk=imp_id)
    certa = _turma_certa(imp) if imp.importado_por_id else None
    if certa is None or imp.turma.curso.coordenadores.filter(pk=imp.importado_por_id).exists():
        raise PermissionDenied
    antes = imp.turma
    imp.turma = certa
    imp.save(update_fields=["turma"])
    registrar(request.user, "importação devolvida",
              detalhe=f"{imp.arquivo_nome}: {antes} ({antes.curso.habilitacao_nsa}) → {certa} ({certa.curso.habilitacao_nsa})")
    messages.success(request, f"Importação “{imp.arquivo_nome}” devolvida ao curso de {imp.importado_por.username}.")
    return redirect("separar_dados")


def separar(request):
    _admin(request)
    cursos = list(Curso.objects.prefetch_related("coordenadores", "turmas").order_by("nome", "habilitacao_nsa"))
    turmas = []
    for c in cursos:
        c.lista_grafias = c.grafias()
        for t in c.turmas.all():
            cand = _candidatos(t)
            if cand:
                turmas.append({"turma": t, "curso": c, "cand": cand})
    return render(request, "contas/separar.html", {"cursos": cursos, "turmas": turmas, "fora": _fora_do_lugar()})


@require_POST
def tirar_coordenador(request, curso_id, user_id):
    _admin(request)
    curso, user = get_object_or_404(Curso, pk=curso_id), get_object_or_404(User, pk=user_id)
    curso.coordenadores.remove(user)
    registrar(request.user, "vínculo removido", detalhe=f"{user.username} ✗ {curso.habilitacao_nsa}")
    messages.success(request, f"{user.username} não coordena mais “{curso.habilitacao_nsa}”.")
    return redirect("separar_dados")


@require_POST
def mover_grafia(request, curso_id):
    """Tira uma grafia da lista de apelidos de um curso e a leva para outro (ou cria o curso com ela)."""
    _admin(request)
    origem = get_object_or_404(Curso, pk=curso_id)
    grafia = (request.POST.get("grafia") or "").strip()
    if grafia not in [g.strip() for g in origem.apelidos_nsa.splitlines()]:
        messages.error(request, "Essa grafia não está nos apelidos do curso.")
        return redirect("separar_dados")
    destino = Curso.objects.filter(pk=request.POST.get("destino") or 0).first()
    with transaction.atomic():
        origem.apelidos_nsa = "\n".join(g for g in origem.apelidos_nsa.splitlines() if g.strip() != grafia)
        origem.save(update_fields=["apelidos_nsa"])
        if destino is None:
            destino = Curso.objects.filter(habilitacao_nsa=grafia).first() or Curso.objects.create(
                nome=grafia.title()[:120], habilitacao_nsa=grafia)
        elif grafia.upper() != destino.habilitacao_nsa.upper():
            destino.adicionar_grafia(grafia)
    registrar(request.user, "grafia movida", detalhe=f"“{grafia}”: {origem.habilitacao_nsa} → {destino.habilitacao_nsa}")
    messages.success(request, f"Grafia “{grafia}” agora pertence a “{destino.habilitacao_nsa}”.")
    return redirect("separar_dados")


@require_POST
def mover_alunos(request, turma_id, user_id):
    """Leva para um curso de destino os alunos sem data de matrícula da turma e as importações desse usuário."""
    _admin(request)
    turma = get_object_or_404(Turma, pk=turma_id)
    user = get_object_or_404(User, pk=user_id)
    destino = get_object_or_404(Curso, pk=request.POST.get("destino") or 0)
    if destino.pk == turma.curso_id:
        messages.error(request, "Escolha um curso de destino diferente do atual.")
        return redirect("separar_dados")
    imps = Importacao.objects.filter(turma=turma, importado_por=user)
    if not imps.exists() or user.is_superuser or turma.curso.coordenadores.filter(pk=user.pk).exists():
        raise PermissionDenied
    with transaction.atomic():
        nova, _ = Turma.objects.get_or_create(
            curso=destino, ano=turma.ano, serie=turma.serie, nome=turma.nome,
            defaults={"ano_letivo": turma.ano_letivo})
        existentes = set(nova.alunos.values_list("rm", flat=True))
        movidos = 0
        for a in turma.alunos.filter(data_matricula__isnull=True):
            if a.rm in existentes:
                continue
            a.turma = nova
            a.save(update_fields=["turma"])
            movidos += 1
        imps.update(turma=nova)
        ImportacaoMencoes.objects.filter(turma=turma, importado_por=user).update(turma=nova)
    registrar(request.user, "dados separados",
              detalhe=f"{movidos} alunos e importações de {user.username}: {turma} ({turma.curso.nome}) → {destino.habilitacao_nsa}")
    messages.success(request, f"{movidos} aluno(s) e as importações de {user.username} foram para “{destino.habilitacao_nsa}”.")
    return redirect("separar_dados")
