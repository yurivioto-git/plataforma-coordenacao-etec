from io import BytesIO

import openpyxl
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from buscaativa.models import Contato
from escola.models import Aluno, Curso, RegistroAuditoria
from frequencia.models import Alerta
from frequencia.servicos import importar
from frequencia.tests import fabrica


class EvidenciaTest(TestCase):
    def setUp(self):
        self.coord = User.objects.create_user("coord", password="x" * 12)
        self.curso = Curso.objects.create(nome="DS AMS", habilitacao_nsa=fabrica.HAB)
        self.curso.coordenadores.add(self.coord)
        importar(fabrica.relacao([("90001", "ALUNA FICTICIA UM", 100, 40), ("90002", "ALUNO FICTICIO DOIS", 100, 1)],
                                 ano=timezone.localdate().year), "a.xlsx", self.coord)
        self.a = Aluno.objects.get(rm="90001")
        Contato.objects.create(aluno=self.a, data=timezone.now(), canal="whatsapp", com_quem="MAE FICTICIA",
                               resultado="retorno", anotacoes="SEGREDO-INTERNO", registrado_por=self.coord)
        self.client.force_login(self.coord)
        self.q = {"curso": self.curso.pk, "inicio": f"{timezone.localdate().year}-01-01",
                  "fim": timezone.localdate().isoformat()}

    def test_tela_so_rm_omite_nomes_e_anotacoes(self):
        r = self.client.get(reverse("evidencia"), self.q)
        self.assertContains(r, "RM 90001")
        self.assertNotContains(r, "ALUNA FICTICIA UM")
        self.assertNotContains(r, "SEGREDO-INTERNO")
        self.assertEqual(r.context["ev"]["resumo"]["alunos"], 1)
        self.assertEqual(r.context["ev"]["resumo"]["no_prazo"], 1)

    def test_com_nomes(self):
        r = self.client.get(reverse("evidencia"), {**self.q, "nomes": "1"})
        self.assertContains(r, "ALUNA FICTICIA UM")
        self.assertContains(r, "SEGREDO-INTERNO")

    def test_pdf_e_excel(self):
        r = self.client.get(reverse("evidencia"), {**self.q, "formato": "pdf"})
        self.assertTrue(r.content.startswith(b"%PDF"))
        r = self.client.get(reverse("evidencia"), {**self.q, "formato": "xlsx"})
        wb = openpyxl.load_workbook(BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ["Resumo", "Alunos", "Linha do tempo"])
        texto = " ".join(str(c.value) for ws in wb for row in ws.iter_rows() for c in row if c.value)
        self.assertNotIn("ALUNA FICTICIA", texto)
        self.assertNotIn("SEGREDO-INTERNO", texto)
        r = self.client.get(reverse("evidencia"), {**self.q, "formato": "pdf", "nomes": "1"})
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertTrue(RegistroAuditoria.objects.filter(acao__startswith="relatório de evidência").exists())

    def test_outro_usuario_nao_ve_curso(self):
        outro = User.objects.create_user("outro", password="x" * 12)
        self.client.force_login(outro)
        r = self.client.get(reverse("evidencia"), self.q)
        self.assertEqual(r.context.get("ev"), None)
