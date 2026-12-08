from django.conf import settings
from django.db import models


class Curso(models.Model):
    """Habilitação técnica. Cada coordenador vê apenas os cursos a que está vinculado."""

    nome = models.CharField("nome curto", max_length=120)
    habilitacao_nsa = models.CharField(
        "habilitação no NSA", max_length=200, unique=True,
        help_text="Texto exatamente como aparece no cabeçalho das exportações do NSA.",
    )
    coordenadores = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="cursos_coordenados", blank=True)
    leitores = models.ManyToManyField(
        settings.AUTH_USER_MODEL, related_name="cursos_leitura", blank=True,
        help_text="Direção, Orientação Educacional etc. (somente leitura e registro de Busca Ativa).",
    )

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Turma(models.Model):
    curso = models.ForeignKey(Curso, on_delete=models.CASCADE, related_name="turmas")
    ano = models.PositiveIntegerField()
    serie = models.CharField("módulo/série", max_length=40)
    nome = models.CharField(max_length=40, help_text="Ex.: TURMA A")

    class Meta:
        ordering = ["curso", "-ano", "serie", "nome"]
        constraints = [models.UniqueConstraint(fields=["curso", "ano", "serie", "nome"], name="turma_unica")]

    def __str__(self):
        return f"{self.serie} {self.nome} ({self.ano})"

    @property
    def rotulo(self):
        serie = self.serie.replace(" SERIE", "ª série").replace(" MODULO", "º módulo")
        return f"{serie} – {self.nome.title()}"


class Aluno(models.Model):
    class Situacao(models.TextChoices):
        ATIVO = "ativo", "Ativo"
        TRANSFERIDO = "transferido", "Transferido"
        EVADIDO = "evadido", "Evadido / abandono"
        CANCELADO = "cancelado", "Matrícula cancelada"
        CONCLUIDO = "concluido", "Concluído"

    rm = models.CharField("RM", max_length=20)
    nome = models.CharField(max_length=200)
    turma = models.ForeignKey(Turma, on_delete=models.CASCADE, related_name="alunos")
    data_matricula = models.DateField(null=True, blank=True)
    situacao = models.CharField(max_length=20, choices=Situacao.choices, default=Situacao.ATIVO)
    # Contatos: preenchidos manualmente (não vêm nas exportações de faltas).
    responsavel = models.CharField("responsável", max_length=200, blank=True)
    telefone_responsavel = models.CharField("telefone do responsável", max_length=30, blank=True,
                                            help_text="Com DDD, só números. Ex.: 17999998888")
    email_responsavel = models.EmailField("e-mail do responsável", blank=True)
    observacoes = models.TextField("observações", blank=True)

    class Meta:
        ordering = ["nome"]
        constraints = [models.UniqueConstraint(fields=["turma", "rm"], name="aluno_unico_turma")]

    def __str__(self):
        return f"{self.nome} ({self.rm})"


class RegistroAuditoria(models.Model):
    """LGPD: quem acessou ou alterou dados de qual aluno, e quando."""

    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    quando = models.DateTimeField(auto_now_add=True)
    acao = models.CharField(max_length=60)
    aluno = models.ForeignKey(Aluno, on_delete=models.SET_NULL, null=True, blank=True)
    detalhe = models.CharField(max_length=300, blank=True)

    class Meta:
        ordering = ["-quando"]
        verbose_name = "registro de auditoria"
        verbose_name_plural = "registros de auditoria"

    def __str__(self):
        return f"{self.quando:%d/%m/%Y %H:%M} {self.usuario} {self.acao}"


def registrar(usuario, acao, aluno=None, detalhe=""):
    RegistroAuditoria.objects.create(
        usuario=usuario if getattr(usuario, "is_authenticated", False) else None,
        acao=acao, aluno=aluno, detalhe=detalhe[:300],
    )
