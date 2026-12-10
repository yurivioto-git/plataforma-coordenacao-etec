from django.conf import settings
from django.db import models


class Curso(models.Model):
    """Habilitação técnica. Cada coordenador vê apenas os cursos a que está vinculado."""

    nome = models.CharField("nome curto", max_length=120)
    habilitacao_nsa = models.CharField(
        "habilitação no NSA", max_length=200, unique=True,
        help_text="Texto exatamente como aparece no cabeçalho das exportações do NSA.",
    )
    apelidos_nsa = models.TextField(
        "outras grafias no NSA", blank=True,
        help_text="Uma por linha. O NSA às vezes muda o texto da habilitação entre turmas (ex.: com ou sem “- ANP”).",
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

    def grafias(self):
        return [self.habilitacao_nsa] + [g.strip() for g in self.apelidos_nsa.splitlines() if g.strip()]

    def adicionar_grafia(self, texto):
        if texto.upper() not in (g.upper() for g in self.grafias()):
            self.apelidos_nsa = (self.apelidos_nsa.strip() + "\n" + texto).strip()
            self.save(update_fields=["apelidos_nsa"])


def mesma_habilitacao(a: str, b: str) -> bool:
    """Igualdade EXATA (sem diferença de caixa ou espaços). Cursos de nome parecido são cursos distintos:
    juntar grafias é decisão do administrador (campo “outras grafias”) ou do próprio coordenador, nos cursos dele."""
    return " ".join(a.upper().split()) == " ".join(b.upper().split())


def mesma_habilitacao_com_sufixo(a: str, b: str) -> bool:
    """Tolerância de sufixo (“... - AMS” e “... - AMS - ANP”). Só vale dentro dos cursos do próprio coordenador."""
    a, b = " ".join(a.upper().split()), " ".join(b.upper().split())
    return a == b or a.startswith(b + " -") or b.startswith(a + " -")


class Turma(models.Model):
    curso = models.ForeignKey(Curso, on_delete=models.CASCADE, related_name="turmas")
    ano = models.PositiveIntegerField("ano de ingresso", help_text="Campo “Ano” do cabeçalho do NSA.")
    ano_letivo = models.PositiveIntegerField(null=True, blank=True, help_text="Ano dos dados mais recentes importados.")
    serie = models.CharField("módulo/série", max_length=40)
    nome = models.CharField(max_length=40, help_text="Ex.: TURMA A")
    arquivada = models.BooleanField(default=False, help_text="Ano encerrado: só consulta (nada é apagado).")
    arquivada_em = models.DateTimeField(null=True, blank=True)
    motivo_arquivamento = models.CharField(max_length=200, blank=True)

    class Meta:
        ordering = ["curso", "serie", "nome", "-ano"]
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


class ContatoResponsavel(models.Model):
    """Contato da família (pai, mãe, avó...) digitado pela coordenação. Vários por aluno."""

    class Parentesco(models.TextChoices):
        MAE = "mae", "Mãe"
        PAI = "pai", "Pai"
        AVO_F = "avo_f", "Avó"
        AVO_M = "avo_m", "Avô"
        TIA = "tia", "Tia / Tio"
        IRMAO = "irmao", "Irmã / Irmão"
        MADRASTA = "madrasta", "Madrasta / Padrasto"
        RESPONSAVEL = "responsavel", "Responsável legal"
        ALUNO = "aluno", "O próprio aluno"
        OUTRO = "outro", "Outro"

    aluno = models.ForeignKey(Aluno, on_delete=models.CASCADE, related_name="contatos_familia")
    nome = models.CharField(max_length=150)
    parentesco = models.CharField(max_length=20, choices=Parentesco.choices, default=Parentesco.MAE)
    parentesco_outro = models.CharField("qual?", max_length=60, blank=True)
    telefone = models.CharField(max_length=30, help_text="Com DDD. Ex.: (17) 99999-8888")
    whatsapp = models.BooleanField("tem WhatsApp", default=True)
    criado_em = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["criado_em"]
        verbose_name = "contato do responsável"
        verbose_name_plural = "contatos dos responsáveis"

    def __str__(self):
        return f"{self.nome} ({self.parentesco_rotulo})"

    @property
    def parentesco_rotulo(self):
        if self.parentesco == self.Parentesco.OUTRO and self.parentesco_outro:
            return self.parentesco_outro
        return self.get_parentesco_display()
