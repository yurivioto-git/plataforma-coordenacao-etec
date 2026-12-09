from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.core.exceptions import ValidationError

from .models import Perfil

LIMITE_PENDENTES = 50


class LoginForm(AuthenticationForm):
    def confirm_login_allowed(self, user):
        if not user.is_active:
            perfil = getattr(user, "perfil", None)
            if perfil and perfil.status == Perfil.Status.PENDENTE:
                raise ValidationError(
                    "Seu cadastro ainda aguarda a aprovação do administrador. Você poderá entrar assim que for aprovado.",
                    code="pendente")
            if perfil and perfil.status == Perfil.Status.RECUSADO:
                raise ValidationError("Seu cadastro não foi aprovado. Fale com o administrador da plataforma.",
                                      code="recusado")
            raise ValidationError("Esta conta está desativada. Fale com o administrador da plataforma.",
                                  code="desativada")
        super().confirm_login_allowed(user)


class CadastroForm(forms.Form):
    nome = forms.CharField(label="Nome completo", max_length=150)
    email = forms.EmailField(label="E-mail institucional", help_text="Use o seu e-mail @cps.sp.gov.br.")
    curso = forms.CharField(
        label="Curso que você coordena", max_length=200,
        help_text="Ex.: Técnico em Administração (MTec). O administrador confere antes de liberar.")
    usuario = forms.CharField(label="Usuário (para entrar)", max_length=150,
                              help_text="Letras, números e . _ - apenas. Ex.: maria.silva")
    senha1 = forms.CharField(label="Senha", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
                             help_text="Pelo menos 10 caracteres. Só você saberá a senha: o administrador não a vê.")
    senha2 = forms.CharField(label="Repita a senha", widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}))
    aceite = forms.BooleanField(
        label="Sou coordenador(a) do curso informado e vou usar os dados dos alunos (menores de idade) só para o "
              "acompanhamento pedagógico, conforme a LGPD.")
    site = forms.CharField(required=False, widget=forms.HiddenInput)  # isca para robôs

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for nome, campo in self.fields.items():
            if nome != "aceite":
                campo.widget.attrs.setdefault("class", "form-control")
            else:
                campo.widget.attrs.setdefault("class", "form-check-input")

    def clean_site(self):
        if self.cleaned_data.get("site"):
            raise ValidationError("Cadastro recusado.")
        return ""

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        dominios = settings.CADASTRO_DOMINIOS_EMAIL
        if dominios and email.rsplit("@", 1)[-1] not in dominios:
            raise ValidationError("Use o e-mail institucional (" + " ou ".join("@" + d for d in dominios) + ").")
        if get_user_model().objects.filter(email__iexact=email).exists():
            raise ValidationError("Já existe um cadastro com este e-mail. Se esqueceu a senha, peça ao administrador "
                                  "um link de redefinição.")
        return email

    def clean_usuario(self):
        usuario = self.cleaned_data["usuario"].strip()
        User = get_user_model()
        User._meta.get_field("username").run_validators(usuario)
        if User.objects.filter(username__iexact=usuario).exists():
            raise ValidationError("Este usuário já existe. Escolha outro.")
        return usuario

    def clean(self):
        dados = super().clean()
        if Perfil.objects.filter(status=Perfil.Status.PENDENTE).count() >= LIMITE_PENDENTES:
            raise ValidationError("Há cadastros demais aguardando aprovação. Avise o administrador.")
        if dados.get("senha1") and dados.get("senha1") != dados.get("senha2"):
            self.add_error("senha2", "As senhas não conferem.")
        elif dados.get("senha1"):
            candidato = get_user_model()(username=dados.get("usuario", ""), email=dados.get("email", ""),
                                         first_name=(dados.get("nome") or "").split(" ")[0])
            try:
                password_validation.validate_password(dados["senha1"], candidato)
            except ValidationError as e:
                self.add_error("senha1", e)
        return dados
