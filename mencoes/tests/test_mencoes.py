import shutil
from io import BytesIO
from pathlib import Path
from unittest import skipUnless

import openpyxl
from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from PIL import Image, ImageDraw, ImageFont

from escola.models import ContatoResponsavel, Curso
from frequencia.models import Alerta
from frequencia.servicos import importar
from frequencia.tests import fabrica
from mencoes import leitor_pdf
from mencoes.leitor_pdf import LinhaAluno, ResultadoPdf
from mencoes.models import Mencao, RiscoMencoes
from mencoes.servicos import ImportacaoInvalida, bimestre_do_nome, importar_pdf

COMPS = ["LP", "MAT", "FIS", "QUI", "PW I", "BD I"]
NOTAS = {
    "90001": ["I", "I", "I", "I", "B", "R"],   # 4 I -> risco de reprovação
    "90002": ["MB", "I", "B", "R", "MB", "I"],  # 2 I -> risco de PP
}
FONTE = next((p for p in ["/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                          "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf"] if Path(p).exists()), None)


def pdf_ficticio(linhas, comps=COMPS, semestre=2, ano=2027):
    """Desenha um "Divulgação dos Resultados Finais" fictício (imagem dentro de PDF, como o do NSA)."""
    W, H = 2339, 1653
    img = Image.new("L", (W, H), 255)
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(FONTE, 22)
    d.text((140, 240), f"Semestre/Ano: {semestre}º SEMESTRE/{ano}", font=f, fill=0)
    d.text((140, 280), f"Curso: {fabrica.HAB} - TURMA A", font=f, fill=0)
    d.text((1100, 280), "Módulo/Série: 1ª SÉRIE - A", font=f, fill=0)
    topo, base_cab, alt = 360, 560, 34
    xs = [120, 300, 360, 420, 480] + [480 + 60 * (i + 1) for i in range(len(comps) + 4)] + [2200]
    fundo = base_cab + alt * len(linhas)
    for y in [topo, base_cab] + [base_cab + alt * (k + 1) for k in range(len(linhas))]:
        d.line((xs[0], y, xs[-1], y), fill=0, width=2)
    for x in xs:
        d.line((x, topo, x, fundo), fill=0, width=2)
    for j, c in enumerate(comps):
        t = Image.new("L", (180, 40), 255)
        ImageDraw.Draw(t).text((4, 6), c, font=f, fill=0)
        t = t.rotate(90, expand=True)
        img.paste(t, (xs[4 + j] + 10, base_cab - 190))
    for k, (rm, notas, res) in enumerate(linhas):
        y = base_cab + alt * k + 5
        d.text((xs[0] + 40, y), rm, font=f, fill=0)
        for j, v in enumerate(notas):
            d.text((xs[4 + j] + 30 - 7 * len(v), y), v, font=f, fill=0)
        d.text((xs[-2] + 60, y), res, font=f, fill=0)
    saida = BytesIO()
    img.convert("RGB").save(saida, "PDF", resolution=200)
    return saida.getvalue()


@skipUnless(FONTE and shutil.which("tesseract") and shutil.which("pdftoppm"), "precisa de tesseract e poppler")
class LeitorPdfTest(TestCase):
    def test_le_cabecalho_rms_e_mencoes(self):
        linhas = [(rm, n, "CURSANDO") for rm, n in NOTAS.items()] + [("90003", [], "TRANSFERIDO")]
        r = leitor_pdf.ler(pdf_ficticio(linhas))
        self.assertEqual((r.serie, r.ano, r.semestre, r.turma), (1, 2027, 2, "A"))
        self.assertEqual(r.curso, fabrica.HAB)
        self.assertEqual(r.componentes, COMPS)
        self.assertEqual([a.rm for a in r.alunos], ["90001", "90002", "90003"])
        for a in r.alunos[:2]:
            self.assertEqual([a.mencoes[c] for c in COMPS], NOTAS[a.rm])
        self.assertEqual(r.alunos[2].mencoes, {})


def leitor_falso(semestre=2, extra_rm=None):
    def ler(_conteudo):
        alunos = [LinhaAluno(rm=rm, mencoes=dict(zip(COMPS, n)), resultado="CURSANDO") for rm, n in NOTAS.items()]
        if extra_rm:
            alunos.append(LinhaAluno(rm=extra_rm, mencoes={"LP": "B"}))
        return ResultadoPdf(curso=fabrica.HAB, serie=1, turma="A", ano=2027, semestre=semestre,
                            componentes=COMPS, alunos=alunos)
    return ler


class MencoesTest(TestCase):
    def setUp(self):
        self.coord = User.objects.create_user("coord", password="x" * 12)
        Curso.objects.create(nome="DS AMS", habilitacao_nsa=fabrica.HAB).coordenadores.add(self.coord)
        importar(fabrica.relacao([("90001", "ALUNA FICTICIA UM", 100, 30), ("90002", "ALUNO FICTICIO DOIS", 100, 2)]),
                 "rel.xlsx", self.coord)

    def importar(self, bim=3, conteudo=b"pdf1", **kw):
        return importar_pdf(conteudo, f"RESULTADO {bim}º bim.pdf", self.coord, bim, leitor=leitor_falso(**kw))

    def test_bimestre_pelo_nome(self):
        self.assertEqual(bimestre_do_nome("RESULTADO FINAL 2º DS AMS  3º bim.pdf"), 3)
        self.assertEqual(bimestre_do_nome("RESULTADO FINAL 1º DS AMS ANP 3º Bim.pdf"), 3)
        self.assertIsNone(bimestre_do_nome("RESULTADO FINAL 1º DS AMS ANP 2026.pdf"))

    def test_risco_alerta_e_repetido(self):
        imp, rep = self.importar(extra_rm="99999")
        self.assertFalse(rep)
        self.assertEqual(imp.alunos, 2)
        self.assertEqual(imp.rms_nao_encontrados, "99999")
        self.assertEqual(Mencao.objects.count(), 12)
        r1 = RiscoMencoes.objects.get(aluno__rm="90001")
        r2 = RiscoMencoes.objects.get(aluno__rm="90002")
        self.assertEqual((r1.quantidade_i, r1.nivel), (4, "reprovacao"))
        self.assertEqual((r2.quantidade_i, r2.nivel, r2.lista_i), (2, "pp", ["MAT", "BD I"]))
        self.assertTrue(Alerta.objects.filter(aluno__rm="90001", tipo="mencoes", resolvido_em=None).exists())
        _, rep = self.importar(extra_rm="99999")
        self.assertTrue(rep)

    def test_semestre_errado(self):
        with self.assertRaises(ImportacaoInvalida):
            self.importar(bim=1, semestre=2)

    def test_telas_juntam_faltas_e_mencoes(self):
        self.importar()
        a1 = RiscoMencoes.objects.get(aluno__rm="90001").aluno
        ContatoResponsavel.objects.create(aluno=a1, nome="Mãe Fictícia", parentesco="mae", telefone="17999990000")
        self.client.force_login(self.coord)
        r = self.client.get(reverse("alertas"))
        self.assertContains(r, "Risco de reprovação")
        self.assertContains(r, "Risco de PP")
        self.assertEqual(r.content.decode().count("ALUNA FICTICIA UM"), 1)  # uma linha por aluno
        self.assertContains(r, "wa.me/5517999990000")
        r = self.client.get(reverse("alertas") + "?filtro=reprovacao")
        self.assertNotContains(r, "ALUNO FICTICIO DOIS")
        r = self.client.get(reverse("aluno", args=[a1.pk]))
        self.assertContains(r, "Total de I")
        texto = r.context["texto"]
        self.assertIn("frequência", texto)
        self.assertIn("4 componentes no 3º bimestre", texto)
        self.assertIn("retido", texto)
        r = self.client.get(reverse("painel"))
        self.assertContains(r, "Risco de reprovação")
        self.assertEqual(r.context["cursos"][0]["reprovacao"], 1)
        self.assertEqual(r.context["cursos"][0]["pp"], 1)

    def test_planilha_sem_nomes(self):
        self.importar(bim=3)
        self.importar(bim=4, conteudo=b"pdf2")
        turma = RiscoMencoes.objects.first().aluno.turma
        self.client.force_login(self.coord)
        r = self.client.get(reverse("planilha_mencoes", args=[turma.pk]))
        self.assertEqual(r.status_code, 200)
        wb = openpyxl.load_workbook(BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ["Resumo", "3º Bimestre", "4º Bimestre"])
        tudo = " ".join(str(c) for ws in wb for row in ws.iter_rows(values_only=True) for c in row if c)
        self.assertNotIn("FICTICIA", tudo)
        self.assertIn("Retenção", tudo)
        self.assertIn("Progressão Parcial", tudo)
        r = self.client.get(reverse("planilha_mencoes", args=[turma.pk]) + "?nomes=1")
        wb = openpyxl.load_workbook(BytesIO(r.content))
        self.assertIn("ALUNA FICTICIA UM", [c.value for c in wb["3º Bimestre"]["B"]])

    def test_upload_pdf_pela_tela_exige_bimestre(self):
        self.client.force_login(self.coord)
        from django.core.files.uploadedfile import SimpleUploadedFile
        arq = SimpleUploadedFile("RESULTADO FINAL 2026.pdf", b"%PDF-1.4 nada", content_type="application/pdf")
        r = self.client.post(reverse("importar"), {"arquivos": [arq]}, follow=True)
        self.assertContains(r, "não deu para saber o bimestre")
