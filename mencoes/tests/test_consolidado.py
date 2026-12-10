from django.contrib.auth.models import User
from django.test import Client, TestCase
from django.urls import reverse

from escola.models import Aluno, Curso
from frequencia.servicos import importar
from frequencia.tests import fabrica
from mencoes import exportar, relatorio
from mencoes.models import ImportacaoMencoes, Mencao

ALUNOS = [("90001", "ALUNA FICTICIA UM", 100, 5), ("90002", "ALUNO FICTICIO DOIS", 100, 6),
          ("90003", "ALUNA FICTICIA TRES", 100, 7)]
COMPS = ["LP", "MAT", "FIS", "QUI", "PW I"]
# 3 bimestres. 90001: I em MAT nos 3 (persistente); 90002: piora; 90003: melhora.
NOTAS = {
    1: {"90001": ["B", "I", "B", "B", "B"], "90002": ["B", "B", "B", "B", "B"], "90003": ["I", "I", "I", "B", "B"]},
    2: {"90001": ["B", "I", "I", "B", "B"], "90002": ["B", "I", "B", "B", "B"], "90003": ["I", "I", "B", "B", "B"]},
    3: {"90001": ["B", "I", "I", "I", "I"], "90002": ["I", "I", "B", "B", "B"], "90003": ["B", "B", "B", "B", "B"]},
}


class ConsolidadoTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)
        Curso.objects.create(nome="DS", habilitacao_nsa=fabrica.HAB)
        self.turma = importar(fabrica.relacao(ALUNOS), "r.xlsx", self.admin)[0].turma
        for bim, por_rm in NOTAS.items():
            imp = ImportacaoMencoes.objects.create(turma=self.turma, ano_letivo=self.turma.ano_letivo, bimestre=bim,
                                                   arquivo_nome="x", arquivo_hash=f"h{bim}")
            for rm, vals in por_rm.items():
                a = Aluno.objects.get(rm=rm)
                for j, (c, v) in enumerate(zip(COMPS, vals)):
                    Mencao.objects.create(aluno=a, ano_letivo=self.turma.ano_letivo, bimestre=bim, componente=c,
                                          ordem=j, valor=v, importacao=imp)

    def test_regras(self):
        cons = relatorio.montar(self.turma).consolidado
        l = {x["rm"]: x for x in cons.linhas}
        # 90001: I por bim 1, 2, 3 → hoje 4 (reprovação); acumulado MAT, FIS, QUI, PW I = 4
        self.assertEqual(l["90001"]["i_por_bim"], [1, 2, 4])
        self.assertEqual(l["90001"]["nivel_hoje"], "reprovacao")
        self.assertEqual(l["90001"]["persistentes"], ["MAT", "FIS"])
        self.assertEqual(l["90001"]["tendencia"], "piorou")
        # 90002: hoje 2 I (PP), acumulado 2 (MAT, LP) → PP
        self.assertEqual((l["90002"]["hoje"], len(l["90002"]["acumulado"])), (2, 2))
        # 90003 melhorou; hoje sem I, mas acumulado 3 (LP, MAT, FIS) → PP no pior cenário
        self.assertEqual(l["90003"]["tendencia"], "melhorou")
        self.assertEqual((l["90003"]["nivel_hoje"], l["90003"]["nivel_cons"]), ("ok", "pp"))
        k = cons.kpis
        self.assertEqual((k["hoje_rep"], k["cons_rep"], k["piorou"], k["melhorou"]), (1, 1, 2, 1))
        self.assertEqual(cons.por_componente["persistente"][1], 3)  # MAT persiste em 3 alunos

    def test_tela_excel_e_pdf(self):
        c = Client(); c.force_login(self.admin)
        r = c.get(reverse("apresentacao_mencoes", args=[self.turma.pk]) + "?bim=consolidado")
        self.assertContains(r, "Consolidado das menções")
        self.assertContains(r, "90001")
        self.assertNotContains(r, "FICTICIA")
        r = c.get(reverse("apresentacao_mencoes", args=[self.turma.pk]) + "?bim=consolidado&nomes=1")
        self.assertContains(r, "FICTICIA")
        rel = relatorio.montar(self.turma, True)
        import openpyxl
        from io import BytesIO
        wb = openpyxl.load_workbook(BytesIO(exportar.excel(rel)))
        self.assertIn("Consolidado", wb.sheetnames)
        self.assertTrue(exportar.pdf(rel).startswith(b"%PDF"))
        self.assertTrue(exportar.pdf(relatorio.montar(self.turma)).startswith(b"%PDF"))


class TabelasJsTest(ConsolidadoTest):
    def test_script_de_filtro_carregado_nas_paginas(self):
        c = Client(); c.force_login(self.admin)
        for url in (reverse("painel"), reverse("apresentacao_mencoes", args=[self.turma.pk]) + "?bim=consolidado"):
            self.assertContains(c.get(url), "js/tabelas.js")


class CardsClicaveisTest(ConsolidadoTest):
    def test_card_filtra_grupo_e_mostra_nomes(self):
        c = Client(); c.force_login(self.admin)
        url = reverse("apresentacao_mencoes", args=[self.turma.pk])
        r = c.get(url + "?bim=3&nomes=1&grupo=reprovacao")
        self.assertContains(r, "4 ou mais I")
        self.assertContains(r, "1 aluno")
        self.assertContains(r, "ALUNA FICTICIA UM")           # 90001 tem 4 I no 3º bimestre
        self.assertNotContains(r, "ALUNO FICTICIO DOIS")
        r = c.get(url + "?bim=3")                              # sem o atalho, nomes continuam ocultos
        self.assertNotContains(r, "FICTICI")
        self.assertContains(r, "&grupo=pp#tabela")             # os cards são links para o grupo
        r = c.get(url + "?bim=consolidado&nomes=1&grupo=piorou")
        self.assertContains(r, "Piorou no último bimestre")
        self.assertContains(r, "2 alunos")
        r = c.get(url + "?bim=consolidado&nomes=1&grupo=melhorou")
        self.assertContains(r, "ALUNA FICTICIA TRES")
        self.assertNotContains(r, "ALUNA FICTICIA UM")

    def test_sem_acesso_nao_ve(self):
        c = Client(); c.force_login(User.objects.create_user("x", "x@x.com", "y" * 12))
        self.assertEqual(c.get(reverse("apresentacao_mencoes", args=[self.turma.pk]) + "?nomes=1&grupo=pp").status_code, 404)


class LayoutLargoTest(ConsolidadoTest):
    def test_paginas_largas_sem_container_fixo_e_botao_so_tabela(self):
        c = Client(); c.force_login(self.admin)
        url = reverse("apresentacao_mencoes", args=[self.turma.pk])
        for q in ("?bim=consolidado&nomes=1", "?bim=3&nomes=1"):
            r = c.get(url + q)
            self.assertContains(r, '<main class="container-fluid px-3 pb-5">')
            self.assertContains(r, 'id="so-tabela"')


class PainelConsolidadoTest(ConsolidadoTest):
    def test_painel_usa_acumulado_e_mostra_hoje(self):
        c = Client(); c.force_login(self.admin)
        r = c.get(reverse("painel"))
        m = r.context["cursos"][0]["m"]
        # 90001 reprova (hoje e acumulado); 90002 e 90003 ficam em PP no acumulado, mas só 90002 tem I hoje
        self.assertEqual((m["cons_rep"], m["cons_pp"], m["hoje_rep"], m["hoje_pp"]), (1, 2, 1, 1))
        t = r.context["cursos"][0]["turmas"][0]
        self.assertTrue(t.cons["varios"])
        self.assertContains(r, "bim=consolidado&nomes=1&grupo=cons_rep")
        self.assertContains(r, "pior cenário")
