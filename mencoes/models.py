from django.conf import settings
from django.db import models

from escola.models import Aluno, Turma

LIMITE_REPROVACAO = 4  # 4 ou mais componentes com I na média final = retenção; 1 a 3 = Progressão Parcial


class ImportacaoMencoes(models.Model):
    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name="importacoes_mencoes")
    ano_letivo = models.PositiveIntegerField()
    bimestre = models.PositiveSmallIntegerField()
    arquivo_nome = models.CharField(max_length=255)
    arquivo_hash = models.CharField(max_length=64, db_index=True)
    importado_em = models.DateTimeField(auto_now_add=True)
    importado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    alunos = models.PositiveIntegerField(default=0)
    rms_nao_encontrados = models.TextField(blank=True)
    avisos = models.TextField(blank=True)

    class Meta:
        ordering = ["-importado_em"]
        verbose_name = "importação de menções"
        verbose_name_plural = "importações de menções"

    def __str__(self):
        return f"{self.bimestre}º bim {self.ano_letivo} – {self.turma}"


class Mencao(models.Model):
    class Valor(models.TextChoices):
        MB = "MB", "Muito Bom"
        B = "B", "Bom"
        R = "R", "Regular"
        I = "I", "Insatisfatório"

    aluno = models.ForeignKey(Aluno, on_delete=models.CASCADE, related_name="mencoes")
    ano_letivo = models.PositiveIntegerField()
    bimestre = models.PositiveSmallIntegerField()
    componente = models.CharField(max_length=80)
    ordem = models.PositiveSmallIntegerField(default=0, help_text="Posição da coluna no PDF.")
    valor = models.CharField(max_length=2, choices=Valor.choices)
    importacao = models.ForeignKey(ImportacaoMencoes, on_delete=models.CASCADE, related_name="mencoes")

    class Meta:
        ordering = ["ano_letivo", "bimestre", "ordem"]
        verbose_name = "menção"
        verbose_name_plural = "menções"
        constraints = [models.UniqueConstraint(fields=["aluno", "ano_letivo", "bimestre", "componente"],
                                               name="mencao_unica")]


class RiscoMencoes(models.Model):
    """Situação do aluno pelas menções do bimestre mais recente importado."""

    class Nivel(models.TextChoices):
        OK = "ok", "Sem menção I"
        PP = "pp", "Risco de Progressão Parcial"
        REPROVACAO = "reprovacao", "Risco de reprovação"

    aluno = models.OneToOneField(Aluno, on_delete=models.CASCADE, related_name="risco_mencoes")
    ano_letivo = models.PositiveIntegerField()
    bimestre = models.PositiveSmallIntegerField()
    quantidade_i = models.PositiveSmallIntegerField(default=0)
    componentes_i = models.CharField(max_length=500, blank=True)
    quantidade_i_anterior = models.PositiveSmallIntegerField(null=True, blank=True)
    nivel = models.CharField(max_length=12, choices=Nivel.choices, default=Nivel.OK)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "risco por menções"
        verbose_name_plural = "riscos por menções"

    @staticmethod
    def nivel_para(qtd):
        if qtd >= LIMITE_REPROVACAO:
            return RiscoMencoes.Nivel.REPROVACAO
        return RiscoMencoes.Nivel.PP if qtd else RiscoMencoes.Nivel.OK

    @property
    def lista_i(self):
        return [c for c in self.componentes_i.split(";") if c]

    @property
    def tendencia(self):
        if self.quantidade_i_anterior is None:
            return ""
        d = self.quantidade_i - self.quantidade_i_anterior
        return "piorou" if d > 0 else "melhorou" if d < 0 else "igual"
