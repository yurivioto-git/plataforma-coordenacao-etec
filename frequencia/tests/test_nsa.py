from datetime import date
from decimal import Decimal

from django.contrib.auth.models import User
from django.test import TestCase, override_settings
from django.urls import reverse

from buscaativa.models import Contato
from escola.models import Aluno, Curso
from frequencia import nsa
from frequencia.models import Alerta, FaltaDiaria
from frequencia.servicos import CursoNaoCadastrado, importar

from . import fabrica

ALUNOS = [("90001", "ALUNA FICTICIA UM", 100, 5), ("90002", "ALUNO FICTICIO DOIS", 100, 30)]
DIARIA = [
    ("90001", "ALUNA FICTICIA UM", {"MATEMÁTICA": [0, None, 0, None, 2], "PROGRAMAÇÃO WEB I": [None, 0, None, 0, 0]}),
    ("90002", "ALUNO FICTICIO DOIS", {"MATEMÁTICA": [0, None, 2, None, 2], "PROGRAMAÇÃO WEB I": [None, 2, None, 2, 2]}),
]


class LeituraTest(TestCase):
    def test_relacao(self):
        r = nsa.ler(fabrica.relacao(ALUNOS))
        self.assertEqual(r.tipo, "relacao")
        self.assertEqual(r.cabecalho.turma, "TURMA A")
        self.assertEqual(r.cabecalho.serie, "1 SERIE")
        self.assertEqual(r.cabecalho.periodo_fim, date(2027, 3, 20))
        self.assertEqual([a.faltas for a in r.alunos], [5, 30])
        self.assertEqual(r.alunos[1].percentual, Decimal("70.00"))

    def test_diaria(self):
        r = nsa.ler(fabrica.diaria(DIARIA))
        self.assertEqual(r.tipo, "diaria")
        a1, a2 = r.alunos
        self.assertEqual(len(a1.componentes), 2)
        self.assertEqual(a1.componentes[0].faltas_por_dia[date(2027, 3, 16)], 0)
        self.assertNotIn(date(2027, 3, 17), a1.componentes[0].faltas_por_dia)
        # Aluno 1 teve presença em Programação Web no último dia -> 0 dias seguidos.
        self.assertEqual(a1.dias_ausente_seguidos(), 0)
        # Aluno 2 faltou tudo de 17 a 20/03 (4 dias letivos).
        self.assertEqual(a2.dias_ausente_seguidos(), 4)

    def test_arquivo_estranho(self):
        with self.assertRaises(nsa.FormatoInvalido):
            nsa.ler(_planilha_vazia())


def _planilha_vazia():
    from io import BytesIO

    import openpyxl
    wb = openpyxl.Workbook()
    wb.active.append(["nada aqui"])
    b = BytesIO()
    wb.save(b)
    return b.getvalue()


@override_settings(ALERTA_FREQUENCIA_MINIMA=80, ALERTA_DIAS_CONSECUTIVOS=3)
class ImportacaoTest(TestCase):
    def setUp(self):
        self.coord = User.objects.create_user("coord", password="x" * 12)
        self.curso = Curso.objects.create(nome="DS AMS", habilitacao_nsa=fabrica.HAB)
        self.curso.coordenadores.add(self.coord)

    def test_curso_desconhecido(self):
        with self.assertRaises(CursoNaoCadastrado):
            importar(fabrica.relacao(ALUNOS, hab="OUTRO CURSO - X"), "x.xlsx", self.coord)

    def test_relacao_gera_alerta_e_nao_duplica(self):
        conteudo = fabrica.relacao(ALUNOS)
        imp, repetido = importar(conteudo, "rel.xlsx", self.coord)
        self.assertFalse(repetido)
        self.assertEqual(Aluno.objects.count(), 2)
        self.assertEqual(Alerta.objects.filter(tipo="frequencia").count(), 1)
        _, repetido = importar(conteudo, "rel.xlsx", self.coord)
        self.assertTrue(repetido)
        self.assertEqual(Aluno.objects.count(), 2)

    def test_diaria_consecutivas_e_resolucao_automatica(self):
        importar(fabrica.diaria(DIARIA), "d.xlsx", self.coord)
        self.assertEqual(FaltaDiaria.objects.count(), 12)
        al = Alerta.objects.get(tipo="consecutivas")
        self.assertEqual(al.aluno.rm, "90002")
        # Nova exportação: aluno voltou no último dia -> alerta encerra sozinho.
        novo = [DIARIA[0], ("90002", "ALUNO FICTICIO DOIS",
                            {"MATEMÁTICA": [0, None, 2, None, 0], "PROGRAMAÇÃO WEB I": [None, 2, None, 2, 0]})]
        importar(fabrica.diaria(novo), "d2.xlsx", self.coord)
        al.refresh_from_db()
        self.assertIsNotNone(al.resolvido_em)
        self.assertTrue(al.resolvido_automaticamente)

    def test_outro_coordenador_nao_ve(self):
        importar(fabrica.relacao(ALUNOS), "rel.xlsx", self.coord)
        outro = User.objects.create_user("outro", password="y" * 12)
        self.client.force_login(outro)
        aluno = Aluno.objects.first()
        self.assertEqual(self.client.get(reverse("aluno", args=[aluno.pk])).status_code, 404)
        self.assertNotContains(self.client.get(reverse("alertas")), aluno.nome)

    def test_telas_e_busca_ativa(self):
        importar(fabrica.relacao(ALUNOS), "rel.xlsx", self.coord)
        importar(fabrica.diaria(DIARIA), "d.xlsx", self.coord)
        self.client.force_login(self.coord)
        for nome in ["painel", "alertas", "importar"]:
            self.assertEqual(self.client.get(reverse(nome)).status_code, 200, nome)
        aluno = Aluno.objects.get(rm="90002")
        aluno.telefone_responsavel = "(17) 99999-0000"
        aluno.save()
        r = self.client.get(reverse("aluno", args=[aluno.pk]))
        self.assertContains(r, "https://wa.me/5517999990000")
        self.assertContains(r, "Copiar mensagem")
        self.assertEqual(self.client.get(reverse("turma", args=[aluno.turma.pk])).status_code, 200)
        r = self.client.post(reverse("registrar_contato", args=[aluno.pk]), {
            "data": "2027-03-20T10:00", "canal": "whatsapp", "resultado": "retorno", "resolver_alerta": "on"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(Contato.objects.count(), 1)
        self.assertFalse(Alerta.objects.filter(aluno=aluno, resolvido_em__isnull=True).exists())

    def test_upload_pela_tela(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(self.coord)
        r = self.client.post(reverse("importar"), {"arquivos": [
            SimpleUploadedFile("rel.xlsx", fabrica.relacao(ALUNOS)),
            SimpleUploadedFile("d.xlsx", fabrica.diaria(DIARIA)),
        ]}, follow=True)
        self.assertContains(r, "importada", count=2)

    def test_login_obrigatorio(self):
        r = self.client.get(reverse("painel"))
        self.assertEqual(r.status_code, 302)
        self.assertIn(reverse("login"), r["Location"])


class PrimeiroAcessoTest(TestCase):
    def test_cria_admin_com_codigo(self):
        from escola.primeiro_acesso import codigo_atual
        self.assertContains(self.client.get(reverse("login")), "Criar o administrador")
        self.client.get(reverse("primeiro_acesso"))
        dados = {"nome": "Coordenador Teste", "usuario": "coord", "email": "", "senha1": "Senha-Forte-2027", "senha2": "Senha-Forte-2027"}
        r = self.client.post(reverse("primeiro_acesso"), dict(dados, codigo="ERRADO"))
        self.assertContains(r, "Código incorreto")
        r = self.client.post(reverse("primeiro_acesso"), dict(dados, codigo=codigo_atual(criar=False)))
        self.assertRedirects(r, reverse("painel"))
        self.assertTrue(User.objects.get(username="coord").is_superuser)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("primeiro_acesso")).status_code, 404)


class TresSeriesTest(TestCase):
    """O "Ano" do NSA é o de ingresso; a habilitação pode vir com ou sem "- ANP"."""

    def test_painel_mostra_as_tres_series_no_mesmo_curso(self):
        coord = User.objects.create_user("coord", password="x" * 12)
        base = "DESENVOLVIMENTO DE SISTEMAS - MTEC - AMS"
        Curso.objects.create(nome="DS AMS", habilitacao_nsa=base + " - ANP").coordenadores.add(coord)
        importar(fabrica.relacao(ALUNOS, serie="1 SERIE", ano=2026, hab=base + " - ANP", letivo=2026), "1.xlsx", coord)
        importar(fabrica.relacao(ALUNOS, serie="2 SERIE", ano=2025, hab=base, letivo=2026), "2.xlsx", coord)
        importar(fabrica.relacao([("90009", "ALUNO TRES", 100, 1)], serie="3 SERIE", ano=2024, hab=base, letivo=2026), "3.xlsx", coord)
        self.assertEqual(Curso.objects.count(), 1)
        self.client.force_login(coord)
        r = self.client.get(reverse("painel"))
        for serie in ["1ª série", "2ª série", "3ª série"]:
            self.assertContains(r, serie)


class ContatosFamiliaTest(TestCase):
    def test_varios_contatos_com_whatsapp_editar_remover(self):
        from escola.models import ContatoResponsavel, RegistroAuditoria
        coord = User.objects.create_user("coord", password="x" * 12)
        Curso.objects.create(nome="DS", habilitacao_nsa=fabrica.HAB).coordenadores.add(coord)
        importar(fabrica.relacao(ALUNOS), "rel.xlsx", coord)
        aluno = Aluno.objects.get(rm="90002")
        self.client.force_login(coord)
        url = reverse("contato_familia_adicionar", args=[aluno.pk])
        self.client.post(url, {"nome": "Maria", "parentesco": "mae", "telefone": "(17) 99999-1111", "whatsapp": "on"})
        self.client.post(url, {"nome": "José", "parentesco": "pai", "telefone": "17 98888-2222", "whatsapp": "on"})
        self.client.post(url, {"nome": "Ana", "parentesco": "outro", "parentesco_outro": "Madrinha", "telefone": "1733334444"})
        r = self.client.post(url, {"nome": "Sem DDD", "parentesco": "avo_f", "telefone": "9999"}, follow=True)
        self.assertContains(r, "Informe o telefone com DDD")
        self.assertEqual(aluno.contatos_familia.count(), 3)
        r = self.client.get(reverse("aluno", args=[aluno.pk]))
        self.assertContains(r, "https://wa.me/5517999991111")
        self.assertContains(r, "https://wa.me/5517988882222")
        self.assertNotContains(r, "wa.me/551733334444")  # sem WhatsApp marcado
        self.assertContains(r, "Madrinha")
        pai = ContatoResponsavel.objects.get(nome="José")
        self.client.post(reverse("contato_familia_editar", args=[pai.pk]),
                         {"nome": "José Silva", "parentesco": "pai", "telefone": "17 98888-3333", "whatsapp": "on"})
        pai.refresh_from_db()
        self.assertEqual(pai.nome, "José Silva")
        self.client.post(reverse("contato_familia_remover", args=[pai.pk]))
        self.assertEqual(aluno.contatos_familia.count(), 2)
        self.assertEqual(RegistroAuditoria.objects.filter(acao__startswith="contato da família").count(), 5)
        # outro coordenador não mexe
        outro = User.objects.create_user("outro", password="y" * 12)
        self.client.force_login(outro)
        mae = ContatoResponsavel.objects.get(nome="Maria")
        self.assertEqual(self.client.post(reverse("contato_familia_remover", args=[mae.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("alertas")).status_code, 200)
