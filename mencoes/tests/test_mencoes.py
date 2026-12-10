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


def leitor_falso(semestre=2, extra_rm=None, notas=None, ilegiveis=None):
    def ler(_conteudo):
        alunos = [LinhaAluno(rm=rm, mencoes=dict(zip(COMPS, n)), resultado="CURSANDO", pagina=1, linha=i + 1,
                             ilegiveis=(ilegiveis or {}).get(rm, []))
                  for i, (rm, n) in enumerate((notas or NOTAS).items())]
        for l in alunos:
            for c in l.ilegiveis:
                l.mencoes.pop(c, None)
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
        # Com pendência aberta e sem correções feitas, reenviar o PDF relê tudo (sem duplicar).
        imp2, rep = self.importar(extra_rm="99999")
        self.assertFalse(rep)
        self.assertEqual(Mencao.objects.count(), 12)
        self.assertEqual(imp2.pendencias_abertas.count(), 1)
        # Sem pendências, reenviar o mesmo PDF não faz nada.
        imp3, _ = self.importar(bim=4, conteudo=b"pdf9")
        _, rep = self.importar(bim=4, conteudo=b"pdf9")
        self.assertTrue(rep)

    def test_rm_lido_errado_vira_pendencia_e_associa(self):
        # O OCR leu 90092 no lugar de 90002: a linha vira pendência, com o aluno certo sugerido.
        notas = {"90001": NOTAS["90001"], "90092": NOTAS["90002"]}
        imp, _ = self.importar(notas=notas)
        self.assertEqual(imp.alunos, 1)
        self.assertTrue(imp.precisa_atencao)
        p = imp.pendencias.get()
        self.assertEqual((p.tipo, p.rm_lido, p.sugestao.rm), ("rm", "90092", "90002"))
        self.client.force_login(self.coord)
        r = self.client.get(reverse("importar"))
        self.assertContains(r, "⚠ ver")
        r = self.client.get(reverse("detalhe_importacao_mencoes", args=[imp.pk]))
        self.assertContains(r, "RM 90092 do PDF não foi encontrado")
        self.assertContains(r, "ALUNO FICTICIO DOIS")
        self.assertContains(r, "Sugestão")
        # Associa à mão: lança as menções e recalcula o risco.
        self.client.post(reverse("associar_rm_mencoes", args=[p.pk]), {"aluno": p.sugestao.pk})
        imp.refresh_from_db()
        self.assertEqual(imp.alunos, 2)
        self.assertEqual(RiscoMencoes.objects.get(aluno__rm="90002").quantidade_i, 2)
        self.assertFalse(imp.precisa_atencao)
        self.assertContains(self.client.get(reverse("importar")), "✓")

    def test_celula_ilegivel_vira_pendencia_e_lanca(self):
        imp, _ = self.importar(ilegiveis={"90002": ["MAT"]})
        p = imp.pendencias.get()
        self.assertEqual((p.tipo, p.componente, p.aluno.rm), ("celula", "MAT", "90002"))
        self.assertEqual(RiscoMencoes.objects.get(aluno__rm="90002").quantidade_i, 1)  # só BD I
        self.client.force_login(self.coord)
        self.client.post(reverse("lancar_celula_mencoes", args=[p.pk]), {"valor": "I"})
        self.assertEqual(RiscoMencoes.objects.get(aluno__rm="90002").quantidade_i, 2)
        self.assertFalse(imp.precisa_atencao)

    def test_aluno_que_nao_veio_no_pdf_lanca_a_mao_e_reenvio_reprocessa(self):
        imp, _ = self.importar(notas={"90001": NOTAS["90001"]}, conteudo=b"pdfA")
        self.assertEqual([a.rm for a in imp.alunos_sem_mencao], ["90002"])
        # Reenviar o mesmo PDF (sem correções feitas) relê tudo, sem duplicar.
        imp2, repetido = importar_pdf(b"pdfA", "x 3º bim.pdf", self.coord, 3, leitor=leitor_falso())
        self.assertFalse(repetido)
        self.assertEqual(imp2.alunos, 2)
        self.assertEqual(Mencao.objects.filter(bimestre=3).count(), 12)
        imp3, _ = self.importar(bim=4, notas={"90001": NOTAS["90001"]}, conteudo=b"pdfB")
        self.client.force_login(self.coord)
        aluno = imp3.alunos_sem_mencao.get()
        r = self.client.get(reverse("detalhe_importacao_mencoes", args=[imp3.pk]))
        self.assertContains(r, "sem menções neste bimestre")
        dados = {f"m{i}": "I" for i in range(len(COMPS))}
        self.client.post(reverse("lancar_mencoes_aluno", args=[imp3.pk, aluno.pk]), dados)
        self.assertEqual(RiscoMencoes.objects.get(aluno=aluno).nivel, "reprovacao")
        self.assertFalse(imp3.alunos_sem_mencao.exists())

    def test_outro_curso_nao_ve_detalhe(self):
        imp, _ = self.importar()
        outro = User.objects.create_user("outro", password="y" * 12)
        self.client.force_login(outro)
        self.assertEqual(self.client.get(reverse("detalhe_importacao_mencoes", args=[imp.pk])).status_code, 403)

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
        self.assertEqual(r.context["cursos"][0]["m"]["cons_rep"], 1)
        self.assertEqual(r.context["cursos"][0]["m"]["cons_pp"], 1)

    def test_relatorios_excel_pdf_e_tela(self):
        import zipfile
        self.importar(bim=3)
        self.importar(bim=4, conteudo=b"pdf2")
        turma = RiscoMencoes.objects.first().aluno.turma
        self.client.force_login(self.coord)
        # Excel: resumo + abas por bimestre, com gráficos por disciplina.
        r = self.client.get(reverse("planilha_mencoes", args=[turma.pk]))
        graficos = [n for n in zipfile.ZipFile(BytesIO(r.content)).namelist() if n.startswith("xl/charts/chart")]
        self.assertGreaterEqual(len(graficos), 8)  # 2 no resumo + 3 por bimestre
        wb = openpyxl.load_workbook(BytesIO(r.content))
        ws = wb["3º Bimestre"]
        linhas = {str(row[0]): row for row in ws.iter_rows(values_only=True) if row[0]}
        self.assertEqual(linhas["Total de I por Disciplina"][1:7], (1, 2, 1, 1, 0, 1))
        self.assertIn("Total de MB por Disciplina", linhas)
        # PDF
        r = self.client.get(reverse("relatorio_mencoes", args=[turma.pk]))
        self.assertTrue(r.content.startswith(b"%PDF"))
        self.assertIn("pdf", r["Content-Type"])
        # Tela de apresentação: só RM por padrão
        r = self.client.get(reverse("apresentacao_mencoes", args=[turma.pk]))
        self.assertContains(r, "Total de I por disciplina")
        self.assertContains(r, "90001")
        self.assertNotContains(r, "FICTICIA")
        r = self.client.get(reverse("apresentacao_mencoes", args=[turma.pk]) + "?nomes=1&bim=3")
        self.assertContains(r, "ALUNA FICTICIA UM")
        self.assertContains(r, "não projete em reunião com pais")
        outro = User.objects.create_user("outro2", password="y" * 12)
        self.client.force_login(outro)
        for nome in ("apresentacao_mencoes", "relatorio_mencoes", "planilha_mencoes"):
            self.assertEqual(self.client.get(reverse(nome, args=[turma.pk])).status_code, 404)

    def test_planilha_sem_nomes(self):
        self.importar(bim=3)
        self.importar(bim=4, conteudo=b"pdf2")
        turma = RiscoMencoes.objects.first().aluno.turma
        self.client.force_login(self.coord)
        r = self.client.get(reverse("planilha_mencoes", args=[turma.pk]))
        self.assertEqual(r.status_code, 200)
        wb = openpyxl.load_workbook(BytesIO(r.content))
        self.assertEqual(wb.sheetnames, ["Resumo", "Consolidado", "3º Bimestre", "4º Bimestre"])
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
