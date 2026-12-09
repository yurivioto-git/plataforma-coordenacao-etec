from io import BytesIO

import openpyxl
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from escola.models import Aluno, Curso
from frequencia.servicos import importar
from frequencia.tests import fabrica
from mencoes import resumo
from mencoes.models import ImportacaoMencoes, Mencao, ResumoMencoes

ALUNOS = [("90001", "ALUNA FICTICIA UM", 100, 5), ("90002", "ALUNO FICTICIO DOIS", 100, 6)]


def planilha(linhas, hab=fabrica.HAB, serie="1 SERIE", turma="TURMA A"):
    """Imita o layout do rptMencoesEntregues: curso/turma/série só na 1ª linha; totais no fim."""
    wb = openpyxl.Workbook()
    ws = wb.active
    for _ in range(3):
        ws.append([])
    ws.append([None, None, None, None, None, "Etec Fictícia"])
    for _ in range(5):
        ws.append([])
    ws.append([None, None, None, None, None, None, None, None, None, None, "MENÇÕES"])
    ws.append([None, None, None, "Curso", "Turma", None, None, "Módulo/Série", "Componente", "Bimestre",
               "MB", "B", "R", "I", "Diagnóstico"])
    for n, (comp, bim, mb, b, r, i) in enumerate(linhas):
        ws.append([None, None, None, hab if n == 0 else None, turma if n == 0 else None, None, None,
                   serie if n == 0 else None, comp, f"{bim} BIMESTRE", str(mb), str(b), str(r), str(i), ""])
    ws.append([])
    ws.append([None] * 7 + ["Totais da Turma:"])
    ws.append([None] * 3 + ["Totais Gerais:", None, None, None, None, None, None, "9", "9", "9", "9"])
    s = BytesIO()
    wb.save(s)
    return s.getvalue()


LINHAS = [("MATEMÁTICA", 3, 1, 0, 0, 1), ("ARTE", 3, 0, 1, 0, 0)]


class ResumoTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)
        Curso.objects.create(nome="DS", habilitacao_nsa=fabrica.HAB)
        self.imp, _ = importar(fabrica.relacao(ALUNOS), "r.xlsx", self.admin)
        self.turma = self.imp.turma

    def test_leitura_ignora_totais_e_carrega_cabecalho(self):
        ls = resumo.ler(planilha(LINHAS))
        self.assertEqual(len(ls), 2)
        self.assertEqual((ls[1].curso, ls[1].serie, ls[1].turma), (fabrica.HAB, "1 SERIE", "TURMA A"))
        self.assertEqual((ls[0].mb, ls[0].i, ls[0].bimestre), (1, 1, 3))

    def test_reconhece_o_formato_e_nao_confunde_com_faltas(self):
        self.assertTrue(resumo.e_resumo(planilha(LINHAS)))
        self.assertFalse(resumo.e_resumo(fabrica.relacao(ALUNOS)))

    def _pdf_ficticio(self, valores):
        a = Aluno.objects.get(rm="90001")
        imp = ImportacaoMencoes.objects.create(turma=self.turma, ano_letivo=self.turma.ano_letivo, bimestre=3,
                                               arquivo_nome="x.pdf", arquivo_hash="h")
        for comp, v in valores:
            Mencao.objects.create(aluno=a, ano_letivo=self.turma.ano_letivo, bimestre=3, componente=comp,
                                  valor=v, importacao=imp)

    def test_importar_e_conferir(self):
        c = Client(); c.force_login(self.admin)
        arq = SimpleUploadedFile("rptMencoesEntregues.xlsx", planilha(LINHAS))
        c.post(reverse("importar"), {"arquivos": arq})
        self.assertEqual(ResumoMencoes.objects.filter(turma=self.turma, bimestre=3).count(), 2)
        # reimportar atualiza sem duplicar
        c.post(reverse("importar"), {"arquivos": SimpleUploadedFile("r.xlsx", planilha(LINHAS))})
        self.assertEqual(ResumoMencoes.objects.count(), 2)
        url = reverse("conferencia_mencoes", args=[self.turma.pk, 3])
        self.assertContains(c.get(url), "ainda não foi importado")
        # PDF com um I a menos em Matemática
        self._pdf_ficticio([("MATEMATICA", "MB"), ("Arte", "B")])
        r = c.get(url)
        self.assertContains(r, "1 componente com diferença")
        self.assertEqual(r.context["comp"].divergentes[0]["componente"], "MATEMÁTICA")

    def test_bate(self):
        ResumoMencoes.objects.create(turma=self.turma, ano_letivo=self.turma.ano_letivo, bimestre=3,
                                     componente="ARTE", mb=0, b=1, r=0, i=0, arquivo_nome="x", arquivo_hash="h")
        self._pdf_ficticio([("ARTE", "B")])
        c = Client(); c.force_login(self.admin)
        r = c.get(reverse("conferencia_mencoes", args=[self.turma.pk, 3]))
        self.assertContains(r, "Tudo bate")

    def test_turma_inexistente_e_acesso(self):
        c = Client(); c.force_login(self.admin)
        r = c.post(reverse("importar"), {"arquivos": SimpleUploadedFile("r.xlsx", planilha(LINHAS, serie="3 SERIE"))},
                   follow=True)
        self.assertContains(r, "não existe na plataforma")
        outro = User.objects.create_user("outro", "o@cps.sp.gov.br", "x" * 12)
        c2 = Client(); c2.force_login(outro)
        self.assertEqual(c2.get(reverse("conferencia_mencoes", args=[self.turma.pk, 3])).status_code, 404)
