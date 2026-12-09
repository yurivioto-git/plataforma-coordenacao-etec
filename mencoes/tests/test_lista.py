from io import BytesIO

import openpyxl
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from escola.models import Aluno, Curso
from frequencia.servicos import importar
from frequencia.tests import fabrica
from mencoes import leitor_lista, resumo
from mencoes.models import Mencao, RiscoMencoes, ResumoMencoes

from .test_resumo import planilha

ALUNOS = [("90001", "ALUNA FICTICIA UM", 100, 5), ("90002", "ALUNO FICTICIO DOIS", 100, 6),
          ("90003", "ALUNA FICTICIA TRES", 100, 7)]
COMPS = ["LP", "MAT", "PW I", "BD I", "ARTE"]
NOTAS = {"90001": ["I", "I", "I", "I", "B"], "90002": ["MB", "I", "B", "R", "MB"], "90003": ["B", "B", "B", "B", "B"]}


def lista(notas=NOTAS, bim=3, serie="1 SERIE", ano=2027):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Lista de Menções"])
    ws.append([f"Habilitação: {fabrica.HAB} Turma: TURMA A Semestre:  Ano: {ano} Módulo/Série: {serie} "
               f"Bimestre/Trimestre: {bim} BIMESTRE"])
    ws.append([])
    ws.append(["RM", "NOME", "GRUPO", "FREQ %"] + COMPS)
    for rm, v in notas.items():
        ws.append([rm, "NOME FICTICIO", "GRUPO A", 90.5] + v)
    s = BytesIO()
    wb.save(s)
    return s.getvalue()


class ListaTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)
        Curso.objects.create(nome="DS", habilitacao_nsa=fabrica.HAB)
        self.turma = importar(fabrica.relacao(ALUNOS), "r.xlsx", self.admin)[0].turma
        self.c = Client(); self.c.force_login(self.admin)

    def enviar(self, conteudo, nome="Lista de Menções.xlsx"):
        return self.c.post(reverse("importar"), {"arquivos": SimpleUploadedFile(nome, conteudo)}, follow=True)

    def test_reconhece_e_le(self):
        c = lista()
        self.assertTrue(leitor_lista.e_lista(c))
        self.assertFalse(leitor_lista.e_lista(fabrica.relacao(ALUNOS)))
        self.assertFalse(leitor_lista.e_lista(planilha([("ARTE", 3, 1, 0, 0, 0)])))
        r, bim = leitor_lista.ler(c)
        self.assertEqual((bim, r.serie, r.ano), (3, 1, 2027))
        self.assertEqual(r.componentes, COMPS)

    def test_importa_menções_e_risco_sem_nomes(self):
        r = self.enviar(lista())
        self.assertContains(r, "importadas")
        self.assertEqual(Mencao.objects.count(), 15)
        self.assertEqual(RiscoMencoes.objects.get(aluno__rm="90001").nivel, "reprovacao")
        self.assertEqual(RiscoMencoes.objects.get(aluno__rm="90002").nivel, "pp")
        self.assertNotIn("FICTICIO", " ".join(Aluno.objects.exclude(rm__startswith="9000").values_list("nome", flat=True)))

    def test_substitui_importacao_anterior_e_informa_divergencias(self):
        self.enviar(lista())
        alterada = {**NOTAS, "90003": ["I", "B", "B", "B", "B"]}
        r = self.enviar(lista(alterada))
        self.assertContains(r, "1 eram diferentes")
        self.assertEqual(Mencao.objects.count(), 15)
        self.assertEqual(Mencao.objects.get(aluno__rm="90003", componente="LP").valor, "I")

    def test_rm_desconhecido_vira_pendencia(self):
        r = self.enviar(lista({**NOTAS, "99999": ["B"] * 5}))
        self.assertContains(r, "precisa de conferência")

    def test_confere_com_o_rpt_usando_abreviaturas(self):
        self.enviar(lista())
        # totais do NSA com nomes por extenso
        linhas = [("LÍNGUA PORTUGUESA", 3, 1, 1, 0, 1), ("MATEMÁTICA", 3, 0, 1, 0, 2),
                  ("PROGRAMAÇÃO WEB I", 3, 0, 2, 0, 1), ("BANCO DE DADOS I", 3, 0, 1, 1, 1), ("ARTE", 3, 1, 2, 0, 0)]
        self.enviar(planilha(linhas), "rpt.xlsx")
        r = self.c.get(reverse("conferencia_mencoes", args=[self.turma.pk, 3]))
        self.assertContains(r, "Tudo bate")


class EsperadosTest(TestCase):
    """Alunos que entram/saem durante o ano não geram ⚠ em bimestres antigos."""

    def setUp(self):
        from datetime import date
        self.admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)
        Curso.objects.create(nome="DS", habilitacao_nsa=fabrica.HAB)
        self.turma = importar(fabrica.relacao(ALUNOS), "r.xlsx", self.admin)[0].turma
        self.c = Client(); self.c.force_login(self.admin)
        self.date = date

    def enviar(self, conteudo):
        return self.c.post(reverse("importar"), {"arquivos": SimpleUploadedFile("Lista.xlsx", conteudo)}, follow=True)

    def test_bimestre_antigo_sem_aluno_novo_nao_alerta(self):
        from mencoes.models import ImportacaoMencoes
        nov = {k: v for k, v in NOTAS.items() if k != "90003"}   # aluno 90003 entrou depois do 1º bim
        self.enviar(lista(nov, bim=1))
        imp1 = ImportacaoMencoes.objects.get(bimestre=1)
        self.assertTrue(imp1.precisa_atencao)                      # último bimestre importado: ainda é alerta
        self.enviar(lista(NOTAS, bim=3))
        self.assertTrue(ImportacaoMencoes.objects.get(bimestre=1).precisa_atencao)   # matriculado em jan: é falha real
        Aluno.objects.filter(rm="90003").update(data_matricula=self.date(2027, 6, 1))  # entrou depois do 1º bim
        self.assertFalse(ImportacaoMencoes.objects.get(bimestre=1).precisa_atencao)
        self.assertEqual([a.rm for a in imp1.sem_mencao_esperados], ["90003"])

    def test_rm_de_aluno_que_saiu_e_esperado_e_conferida_some_o_aviso(self):
        from mencoes.models import ImportacaoMencoes
        self.enviar(lista({**NOTAS, "55555": ["B"] * 5}, bim=1))
        imp1 = ImportacaoMencoes.objects.get(bimestre=1)
        self.assertTrue(imp1.precisa_atencao)
        self.c.post(reverse("marcar_conferida_mencoes", args=[imp1.pk]))
        imp1.refresh_from_db()
        self.assertFalse(imp1.precisa_atencao)
        r = self.c.get(reverse("detalhe_importacao_mencoes", args=[imp1.pk]))
        self.assertContains(r, "conferida por")
        self.c.post(reverse("marcar_conferida_mencoes", args=[imp1.pk]), {"acao": "reabrir"})
        imp1.refresh_from_db()
        self.assertTrue(imp1.precisa_atencao)
