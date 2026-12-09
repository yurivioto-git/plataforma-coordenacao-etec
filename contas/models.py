from django.conf import settings
from django.db import models


class Perfil(models.Model):
    """Situação do cadastro de um usuário. Quem não tem perfil (criado pelo admin) é considerado aprovado."""

    class Status(models.TextChoices):
        PENDENTE = "pendente", "Aguardando aprovação"
        APROVADO = "aprovado", "Aprovado"
        RECUSADO = "recusado", "Recusado"

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.APROVADO)
    curso_informado = models.CharField("curso que coordena (informado)", max_length=200, blank=True)
    solicitado_em = models.DateTimeField(auto_now_add=True)
    aceite_lgpd_em = models.DateTimeField(null=True, blank=True)
    decidido_em = models.DateTimeField(null=True, blank=True)
    decidido_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name="+")
    pode_criar_curso = models.BooleanField(
        "pode criar o curso ao importar", default=False,
        help_text="Coordenador aprovado: a primeira importação do NSA cria o curso e o vincula a ele.")
    redefinicao_solicitada_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "perfil"
        verbose_name_plural = "perfis"

    def __str__(self):
        return f"{self.user} ({self.get_status_display()})"
