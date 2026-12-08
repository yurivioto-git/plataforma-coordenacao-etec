"""Tela de primeiro acesso: cria o administrador quando ainda não há nenhum usuário.

Proteção: exige um código de uso único, gerado no servidor e mostrado só nos logs
do container (Coolify › Logs). Depois que existe um usuário, a tela deixa de funcionar.
"""
import secrets
from pathlib import Path

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model, login, password_validation
from django.contrib.auth.decorators import login_not_required
from django.http import Http404
from django.shortcuts import redirect, render


def _arquivo():
    return Path(settings.DATABASES["default"]["NAME"]).parent / "codigo_primeiro_acesso.txt"


def precisa_configurar():
    return not get_user_model().objects.exists()


def codigo_atual(criar=True):
    arq = _arquivo()
    if arq.exists():
        return arq.read_text().strip()
    if not criar:
        return None
    codigo = secrets.token_hex(4).upper()
    arq.parent.mkdir(parents=True, exist_ok=True)
    arq.write_text(codigo)
    return codigo


class PrimeiroAcessoForm(forms.Form):
    codigo = forms.CharField(label="Código de primeiro acesso", help_text="Aparece nos logs do servidor (Coolify › Logs).")
    nome = forms.CharField(label="Seu nome", max_length=150)
    usuario = forms.CharField(label="Usuário", max_length=150)
    email = forms.EmailField(label="E-mail", required=False)
    senha1 = forms.CharField(label="Senha", widget=forms.PasswordInput)
    senha2 = forms.CharField(label="Repita a senha", widget=forms.PasswordInput)

    def clean_codigo(self):
        if not secrets.compare_digest(self.cleaned_data["codigo"].strip().upper(), codigo_atual(criar=False) or "-"):
            raise forms.ValidationError("Código incorreto.")
        return self.cleaned_data["codigo"]

    def clean(self):
        dados = super().clean()
        if dados.get("senha1") != dados.get("senha2"):
            raise forms.ValidationError("As senhas não conferem.")
        if dados.get("senha1"):
            password_validation.validate_password(dados["senha1"])
        return dados


@login_not_required
def primeiro_acesso(request):
    if not precisa_configurar():
        raise Http404
    codigo_atual()  # garante que o código existe
    form = PrimeiroAcessoForm(request.POST or None)
    for campo in form.fields.values():
        campo.widget.attrs.setdefault("class", "form-control")
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        partes = d["nome"].split(" ", 1)
        user = get_user_model().objects.create_superuser(
            d["usuario"], d["email"], d["senha1"], first_name=partes[0], last_name=partes[1] if len(partes) > 1 else "")
        _arquivo().unlink(missing_ok=True)
        login(request, user)
        return redirect("painel")
    return render(request, "registration/primeiro_acesso.html", {"form": form})
