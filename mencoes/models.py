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

    @property
    def pendencias_abertas(self):
        return self.pendencias.filter(resolvida_em__isnull=True)

    @property
    def alunos_sem_mencao(self):
        """Alunos ativos da turma que ficaram sem nenhuma menção neste bimestre."""
        com = Mencao.objects.filter(ano_letivo=self.ano_letivo, bimestre=self.bimestre,
                                    aluno__turma=self.turma).values("aluno_id")
        return (self.turma.alunos.filter(situacao=Aluno.Situacao.ATIVO).exclude(pk__in=com).order_by("nome"))

    @property
    def precisa_atencao(self):
        return self.pendencias_abertas.exists() or self.alunos_sem_mencao.exists()


class PendenciaMencoes(models.Model):
    """Algo que a leitura do PDF não conseguiu resolver sozinha e que a coordenação confere à mão."""

    class Tipo(models.TextChoices):
        RM = "rm", "RM não encontrado na plataforma"
        CELULA = "celula", "Menção ilegível"

    importacao = models.ForeignKey(ImportacaoMencoes, on_delete=models.CASCADE, related_name="pendencias")
    tipo = models.CharField(max_length=10, choices=Tipo.choices)
    rm_lido = models.CharField(max_length=20, blank=True)
    componente = models.CharField(max_length=80, blank=True)
    mencoes = models.JSONField(default=dict, blank=True, help_text="Menções lidas da linha (tipo RM).")
    componentes_ordem = models.JSONField(default=dict, blank=True)
    aluno = models.ForeignKey(Aluno, on_delete=models.SET_NULL, null=True, blank=True, related_name="+",
                              help_text="Aluno da linha (tipo célula) ou aluno associado depois (tipo RM).")
    sugestao = models.ForeignKey(Aluno, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    pagina = models.PositiveSmallIntegerField(default=0)
    linha = models.PositiveSmallIntegerField(default=0)
    resolvida_em = models.DateTimeField(null=True, blank=True)
    resolvida_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                      related_name="+")
    descartada = models.BooleanField(default=False)

    class Meta:
        ordering = ["resolvida_em", "pagina", "linha", "componente"]
        verbose_name = "pendência de menções"
        verbose_name_plural = "pendências de menções"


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


class ResumoMencoes(models.Model):
    """Totais de MB/B/R/I por componente (relatório “Menções entregues” do NSA), sem alunos."""
    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name="resumos_mencoes")
    ano_letivo = models.PositiveIntegerField()
    bimestre = models.PositiveSmallIntegerField()
    componente = models.CharField(max_length=80)
    mb = models.PositiveIntegerField(default=0)
    b = models.PositiveIntegerField(default=0)
    r = models.PositiveIntegerField(default=0)
    i = models.PositiveIntegerField(default=0)
    arquivo_nome = models.CharField(max_length=255)
    arquivo_hash = models.CharField(max_length=64)
    importado_em = models.DateTimeField(auto_now=True)
    importado_por = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ["turma", "ano_letivo", "bimestre", "id"]
        verbose_name = "resumo de menções (NSA)"
        verbose_name_plural = "resumos de menções (NSA)"
        constraints = [models.UniqueConstraint(fields=["turma", "ano_letivo", "bimestre", "componente"],
                                               name="resumo_mencoes_unico")]
