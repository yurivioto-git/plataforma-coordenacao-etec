from django.conf import settings
from django.db import models

from escola.models import Aluno, Turma


class Importacao(models.Model):
    class Tipo(models.TextChoices):
        RELACAO = "relacao", "Relação de Faltas (totais)"
        DIARIA = "diaria", "Relação diária de Faltas"

    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name="importacoes")
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    arquivo_nome = models.CharField(max_length=255)
    arquivo_hash = models.CharField(max_length=64, db_index=True)
    periodo_inicio = models.DateField(null=True)
    periodo_fim = models.DateField(null=True)
    importado_em = models.DateTimeField(auto_now_add=True)
    importado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    alunos = models.PositiveIntegerField(default=0)
    registros = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["-importado_em"]
        verbose_name = "importação"
        verbose_name_plural = "importações"

    def __str__(self):
        return f"{self.get_tipo_display()} – {self.turma} – {self.importado_em:%d/%m/%Y %H:%M}"


class FrequenciaResumo(models.Model):
    """Total de aulas/faltas do aluno no período (uma linha por aluno, sempre a mais recente)."""

    aluno = models.OneToOneField(Aluno, on_delete=models.CASCADE, related_name="frequencia")
    aulas = models.PositiveIntegerField()
    faltas = models.PositiveIntegerField()
    percentual = models.DecimalField(max_digits=5, decimal_places=2)
    referencia = models.DateField("dados até")
    faltas_consecutivas = models.PositiveIntegerField(
        "dias seguidos de ausência", null=True, blank=True,
        help_text="Calculado só a partir da Relação diária de Faltas.",
    )
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "frequência do aluno"
        verbose_name_plural = "frequências dos alunos"


class FaltaDiaria(models.Model):
    """Uma célula da Relação diária: aluno × dia × componente (só dias com aula)."""

    aluno = models.ForeignKey(Aluno, on_delete=models.CASCADE, related_name="faltas_diarias")
    data = models.DateField(db_index=True)
    componente = models.CharField(max_length=150)
    faltas = models.PositiveSmallIntegerField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["aluno", "data", "componente"], name="falta_unica")]
        indexes = [models.Index(fields=["aluno", "data"])]


class FrequenciaComponente(models.Model):
    aluno = models.ForeignKey(Aluno, on_delete=models.CASCADE, related_name="frequencia_componentes")
    componente = models.CharField(max_length=150)
    aulas = models.PositiveIntegerField()
    faltas = models.PositiveIntegerField()
    percentual = models.DecimalField(max_digits=5, decimal_places=2)

    class Meta:
        ordering = ["componente"]
        constraints = [models.UniqueConstraint(fields=["aluno", "componente"], name="freq_componente_unica")]


class Alerta(models.Model):
    class Tipo(models.TextChoices):
        FREQUENCIA = "frequencia", "Frequência abaixo do mínimo"
        CONSECUTIVAS = "consecutivas", "Dias seguidos de ausência"
        MENCOES = "mencoes", "Menções I (risco de PP ou reprovação)"

    aluno = models.ForeignKey(Aluno, on_delete=models.CASCADE, related_name="alertas")
    tipo = models.CharField(max_length=20, choices=Tipo.choices)
    detalhe = models.CharField(max_length=200)
    criado_em = models.DateTimeField(auto_now_add=True)
    atualizado_em = models.DateTimeField(auto_now=True)
    resolvido_em = models.DateTimeField(null=True, blank=True)
    resolvido_automaticamente = models.BooleanField(default=False)

    class Meta:
        ordering = ["resolvido_em", "-criado_em"]
        constraints = [
            models.UniqueConstraint(
                fields=["aluno", "tipo"], condition=models.Q(resolvido_em__isnull=True), name="alerta_aberto_unico"
            )
        ]

    def __str__(self):
        return f"{self.aluno} – {self.get_tipo_display()}"

    @property
    def aberto(self):
        return self.resolvido_em is None
