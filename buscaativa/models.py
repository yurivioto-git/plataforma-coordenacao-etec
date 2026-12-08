from django.conf import settings
from django.db import models

from escola.models import Aluno
from frequencia.models import Alerta


class Contato(models.Model):
    """Registro de Busca Ativa (contato com aluno/família)."""

    class Canal(models.TextChoices):
        WHATSAPP = "whatsapp", "WhatsApp"
        TELEFONE = "telefone", "Ligação"
        EMAIL = "email", "E-mail"
        PRESENCIAL = "presencial", "Conversa presencial"
        VISITA = "visita", "Visita / Conselho Tutelar"

    class Resultado(models.TextChoices):
        SEM_RESPOSTA = "sem_resposta", "Sem resposta"
        JUSTIFICADO = "justificado", "Faltas justificadas"
        RETORNO = "retorno", "Compromisso de retorno"
        ENCAMINHADO = "encaminhado", "Encaminhado (OE, Conselho Tutelar, saúde...)"
        TRANSFERENCIA = "transferencia", "Pediu transferência / desistência"

    aluno = models.ForeignKey(Aluno, on_delete=models.CASCADE, related_name="contatos")
    alerta = models.ForeignKey(Alerta, on_delete=models.SET_NULL, null=True, blank=True, related_name="contatos")
    data = models.DateTimeField()
    canal = models.CharField(max_length=20, choices=Canal.choices)
    com_quem = models.CharField("com quem falou", max_length=120, blank=True)
    resultado = models.CharField(max_length=20, choices=Resultado.choices)
    anotacoes = models.TextField("anotações", blank=True)
    resolver_alerta = models.BooleanField("encerrar o alerta", default=False)
    registrado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    registrado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-data"]
        verbose_name = "contato de Busca Ativa"
        verbose_name_plural = "contatos de Busca Ativa"

    def __str__(self):
        return f"{self.aluno} – {self.data:%d/%m/%Y} – {self.get_resultado_display()}"
