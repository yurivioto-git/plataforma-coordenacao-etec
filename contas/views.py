from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.tokens import default_token_generator
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.views.decorators.http import require_POST

from escola.models import Curso, registrar

from .forms import CadastroForm
from .models import Perfil

User = get_user_model()


@login_not_required
def cadastro(request):
    if request.user.is_authenticated:
        return redirect("painel")
    form = CadastroForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        partes = d["nome"].strip().split(" ", 1)
        with transaction.atomic():
            user = User(username=d["usuario"], email=d["email"], first_name=partes[0],
                        last_name=partes[1] if len(partes) > 1 else "", is_active=False)
            user.set_password(d["senha1"])
            user.save()
            Perfil.objects.create(user=user, status=Perfil.Status.PENDENTE, curso_informado=d["curso"],
                                  aceite_lgpd_em=timezone.now())
        registrar(user, "cadastro solicitado", detalhe=f"{d['usuario']} · curso informado: {d['curso']}"[:300])
        return render(request, "contas/cadastro_enviado.html", {"nome": partes[0]})
    return render(request, "contas/cadastro.html", {"form": form})


@login_not_required
def esqueci_senha(request):
    """Sem e-mail no servidor: o pedido avisa o administrador, que gera um link de redefinição e o envia."""
    enviado = False
    if request.method == "POST":
        ident = (request.POST.get("identificacao") or "").strip()
        if ident:
            alvo = User.objects.filter(Q(username__iexact=ident) | Q(email__iexact=ident)).first()
            if alvo:
                perfil, _ = Perfil.objects.get_or_create(user=alvo)
                perfil.redefinicao_solicitada_em = timezone.now()
                perfil.save(update_fields=["redefinicao_solicitada_em"])
                registrar(alvo, "redefinição de senha solicitada")
        enviado = True  # resposta igual exista o usuário ou não
    return render(request, "contas/esqueci_senha.html", {"enviado": enviado})


def _superusuario(request):
    if not request.user.is_superuser:
        raise PermissionDenied("Apenas o administrador.")


def gestao(request):
    _superusuario(request)
    perfis = {p.user_id: p for p in Perfil.objects.all()}
    usuarios = list(User.objects.prefetch_related("cursos_coordenados", "cursos_leitura").order_by("first_name", "username"))
    pendentes, demais = [], []
    for u in usuarios:
        u.perfil_ = perfis.get(u.pk)
        (pendentes if u.perfil_ and u.perfil_.status == Perfil.Status.PENDENTE else demais).append(u)
    pendentes.sort(key=lambda u: u.perfil_.solicitado_em)
    return render(request, "contas/gestao.html", {
        "pendentes": pendentes, "usuarios": demais, "cursos": Curso.objects.all(),
    })


@require_POST
def aprovar(request, pk):
    _superusuario(request)
    user = get_object_or_404(User, pk=pk)
    perfil, _ = Perfil.objects.get_or_create(user=user)
    curso_id = request.POST.get("curso")
    with transaction.atomic():
        user.is_active = True
        user.save(update_fields=["is_active"])
        perfil.status = Perfil.Status.APROVADO
        perfil.decidido_em, perfil.decidido_por = timezone.now(), request.user
        perfil.pode_criar_curso = request.POST.get("pode_criar_curso") == "on"
        perfil.save()
        if curso_id:
            get_object_or_404(Curso, pk=curso_id).coordenadores.add(user)
    registrar(request.user, "cadastro aprovado", detalhe=f"{user.username}")
    messages.success(request, f"{user.get_full_name() or user.username} aprovado(a): já pode entrar.")
    return redirect("gestao_usuarios")


@require_POST
def recusar(request, pk):
    _superusuario(request)
    user = get_object_or_404(User, pk=pk)
    perfil, _ = Perfil.objects.get_or_create(user=user)
    if user.is_superuser:
        raise PermissionDenied
    user.is_active = False
    user.save(update_fields=["is_active"])
    perfil.status = Perfil.Status.RECUSADO
    perfil.decidido_em, perfil.decidido_por = timezone.now(), request.user
    perfil.save()
    registrar(request.user, "cadastro recusado", detalhe=f"{user.username}")
    messages.info(request, f"Cadastro de {user.username} recusado.")
    return redirect("gestao_usuarios")


@require_POST
def alternar_ativo(request, pk):
    _superusuario(request)
    user = get_object_or_404(User, pk=pk)
    if user.pk == request.user.pk:
        messages.error(request, "Você não pode desativar a si mesmo.")
        return redirect("gestao_usuarios")
    user.is_active = not user.is_active
    user.save(update_fields=["is_active"])
    perfil, _ = Perfil.objects.get_or_create(user=user)
    if user.is_active and perfil.status != Perfil.Status.APROVADO:
        perfil.status = Perfil.Status.APROVADO
        perfil.save(update_fields=["status"])
    registrar(request.user, "usuário ativado" if user.is_active else "usuário desativado", detalhe=user.username)
    messages.success(request, f"{user.username}: conta {'reativada' if user.is_active else 'desativada'}.")
    return redirect("gestao_usuarios")


@require_POST
def link_senha(request, pk):
    """Gera o link de redefinição de senha (válido por 1 dia). O admin o envia à pessoa; nunca vê a senha."""
    _superusuario(request)
    user = get_object_or_404(User, pk=pk)
    token = default_token_generator.make_token(user)
    caminho = reverse("password_reset_confirm", kwargs={"uidb64": urlsafe_base64_encode(force_bytes(user.pk)),
                                                         "token": token})
    perfil, _ = Perfil.objects.get_or_create(user=user)
    perfil.redefinicao_solicitada_em = None
    perfil.save(update_fields=["redefinicao_solicitada_em"])
    registrar(request.user, "link de redefinição gerado", detalhe=user.username)
    resp = render(request, "contas/link_senha.html", {"alvo": user, "link": request.build_absolute_uri(caminho)})
    resp["Cache-Control"] = "no-store"
    return resp
