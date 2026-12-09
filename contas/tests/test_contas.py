import re

from django.contrib.auth.models import User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from escola.models import Curso
from frequencia.tests import fabrica

from contas.models import Perfil

SENHA = "senha-bem-longa-123"
DADOS = {"nome": "Maria Silva", "email": "maria@cps.sp.gov.br", "usuario": "maria.silva",
         "senha1": SENHA, "senha2": SENHA, "aceite": "on"}
ALUNOS = [("91001", "ALUNA FICTICIA", 100, 5)]
HAB = "ADMINISTRAÇÃO - MTEC - AMS"


def cadastrar(c=None, **extra):
    return (c or Client()).post(reverse("cadastro"), {**DADOS, **extra})


class CadastroTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)

    def test_cadastro_fica_pendente_e_nao_entra(self):
        r = cadastrar()
        self.assertEqual(r.status_code, 200)
        u = User.objects.get(username="maria.silva")
        self.assertFalse(u.is_active)
        self.assertEqual(u.perfil.status, "pendente")
        c = Client()
        r = c.post(reverse("login"), {"username": "maria.silva", "password": SENHA})
        self.assertContains(r, "aprova")
        self.assertNotIn("_auth_user_id", c.session)

    def test_dominio_restrito(self):
        r = cadastrar(email="maria@gmail.com")
        self.assertFalse(User.objects.filter(username="maria.silva").exists())
        self.assertContains(r, "e-mail institucional")

    def test_senha_fraca_e_diferente(self):
        cadastrar(senha1="123", senha2="123")
        cadastrar(senha2="outra-senha-longa-1")
        self.assertFalse(User.objects.filter(username="maria.silva").exists())

    def test_usuario_e_email_unicos(self):
        cadastrar()
        r = cadastrar(usuario="Maria.Silva")
        self.assertEqual(User.objects.count(), 2)
        r = cadastrar(usuario="outra")
        self.assertEqual(User.objects.count(), 2)

    def test_honeypot(self):
        cadastrar(site="http://spam")
        self.assertFalse(User.objects.filter(username="maria.silva").exists())

    def test_sem_aceite(self):
        d = dict(DADOS); d.pop("aceite")
        Client().post(reverse("cadastro"), d)
        self.assertFalse(User.objects.filter(username="maria.silva").exists())

    def test_senha_nunca_exposta_ao_admin(self):
        cadastrar()
        c = Client(); c.force_login(self.admin)
        r = c.get(reverse("gestao_usuarios"))
        self.assertContains(r, "maria.silva")
        self.assertNotContains(r, SENHA)
        self.assertNotIn(SENHA, User.objects.get(username="maria.silva").password)

    def test_aprovar_libera_login(self):
        cadastrar()
        u = User.objects.get(username="maria.silva")
        c = Client(); c.force_login(self.admin)
        c.post(reverse("aprovar_usuario", args=[u.pk]), {"pode_criar_curso": "on"})
        u.refresh_from_db()
        self.assertTrue(u.is_active)
        self.assertTrue(u.perfil.pode_criar_curso)
        c2 = Client()
        c2.post(reverse("login"), {"username": "maria.silva", "password": SENHA})
        self.assertIn("_auth_user_id", c2.session)

    def test_recusar(self):
        cadastrar()
        u = User.objects.get(username="maria.silva")
        c = Client(); c.force_login(self.admin)
        c.post(reverse("recusar_usuario", args=[u.pk]))
        c2 = Client()
        r = c2.post(reverse("login"), {"username": "maria.silva", "password": SENHA})
        self.assertNotIn("_auth_user_id", c2.session)

    def test_desativar_derruba_sessao(self):
        cadastrar()
        u = User.objects.get(username="maria.silva")
        adm = Client(); adm.force_login(self.admin)
        adm.post(reverse("aprovar_usuario", args=[u.pk]))
        c = Client(); c.post(reverse("login"), {"username": "maria.silva", "password": SENHA})
        self.assertEqual(c.get(reverse("painel")).status_code, 200)
        adm.post(reverse("alternar_usuario", args=[u.pk]))
        r = c.get(reverse("painel"))
        self.assertEqual(r.status_code, 302)
        self.assertIn("login", r["Location"])

    def test_so_admin_gerencia(self):
        cadastrar()
        u = User.objects.get(username="maria.silva")
        comum = User.objects.create_user("comum", "c@cps.sp.gov.br", SENHA)
        c = Client(); c.force_login(comum)
        self.assertEqual(c.get(reverse("gestao_usuarios")).status_code, 403)
        for nome in ("aprovar_usuario", "recusar_usuario", "alternar_usuario", "link_senha_usuario"):
            self.assertEqual(c.post(reverse(nome, args=[u.pk])).status_code, 403, nome)
        u.refresh_from_db()
        self.assertFalse(u.is_active)
        anon = Client()
        self.assertEqual(anon.get(reverse("gestao_usuarios")).status_code, 302)


class PrimeiraImportacaoTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)
        for dados in (DADOS, {**DADOS, "nome": "João Souza", "email": "joao@cps.sp.gov.br", "usuario": "joao"}):
            cadastrar(**dados)
        adm = Client(); adm.force_login(self.admin)
        for u in User.objects.exclude(pk=self.admin.pk):
            adm.post(reverse("aprovar_usuario", args=[u.pk]), {"pode_criar_curso": "on"})
        self.maria = Client(); self.maria.login(username="maria.silva", password=SENHA)
        self.joao = Client(); self.joao.login(username="joao", password=SENHA)

    def enviar(self, c, hab=HAB):
        arq = SimpleUploadedFile("rel.xlsx", fabrica.relacao(ALUNOS, hab=hab))
        return c.post(reverse("importar"), {"arquivos": arq}, follow=True)

    def test_primeira_importacao_cria_curso_e_vincula(self):
        self.enviar(self.maria)
        curso = Curso.objects.get()
        self.assertEqual(list(curso.coordenadores.all()), [User.objects.get(username="maria.silva")])
        self.assertEqual(self.maria.get(reverse("painel")).status_code, 200)

    def test_grafias_diferentes_entre_series_mantem_um_curso(self):
        self.enviar(self.maria, hab=HAB + " - ANP")
        arq = SimpleUploadedFile("rel2.xlsx", fabrica.relacao(ALUNOS, serie="2 SERIE", hab=HAB))
        self.maria.post(reverse("importar"), {"arquivos": arq})
        self.assertEqual(Curso.objects.count(), 1)
        self.assertEqual(Curso.objects.get().turmas.count(), 2)

    def test_isolamento_entre_coordenadores(self):
        """Sem vínculo, o coordenador não enxerga turmas de outro curso (404)."""
        self.enviar(self.maria)
        turma = Curso.objects.get().turmas.get()
        outro = User.objects.create_user("outro", "o@cps.sp.gov.br", SENHA)
        c = Client(); c.force_login(outro)
        self.assertIn(c.get(reverse("turma", args=[turma.pk])).status_code, (403, 404))
        self.assertEqual(self.maria.get(reverse("turma", args=[turma.pk])).status_code, 200)

    def test_usuario_sem_permissao_nao_importa(self):
        comum = User.objects.create_user("comum", "c@cps.sp.gov.br", SENHA)
        c = Client(); c.force_login(comum)
        self.assertEqual(c.get(reverse("importar")).status_code, 403)

    def test_aprovado_sem_pode_criar_curso(self):
        u = User.objects.get(username="joao")
        u.perfil.pode_criar_curso = False; u.perfil.save()
        r = self.enviar(self.joao)
        self.assertFalse(Curso.objects.exists())


class SenhaTest(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)
        self.u = User.objects.create_user("ana", "ana@cps.sp.gov.br", SENHA)
        Perfil.objects.get_or_create(user=self.u)

    def test_pedido_registrado_sem_vazar_existencia(self):
        r1 = Client().post(reverse("esqueci_senha"), {"identificacao": "ana"})
        r2 = Client().post(reverse("esqueci_senha"), {"identificacao": "ninguem"})
        self.assertEqual(r1.content.count(b"alert"), r2.content.count(b"alert"))
        self.u.perfil.refresh_from_db()
        self.assertIsNotNone(self.u.perfil.redefinicao_solicitada_em)
        self.assertEqual(len(mail.outbox), 0)

    def test_link_do_admin_redefine_uma_vez(self):
        adm = Client(); adm.force_login(self.admin)
        r = adm.post(reverse("link_senha_usuario", args=[self.u.pk]))
        self.assertIn("no-store", r["Cache-Control"])
        link = re.search(r"/contas/redefinir/[^\"'\s<]+", r.content.decode()).group(0)
        c = Client()
        r = c.get(link, follow=True)
        nova = "nova-senha-muito-boa-9"
        r = c.post(r.redirect_chain[-1][0], {"new_password1": nova, "new_password2": nova}, follow=True)
        self.u.refresh_from_db()
        self.assertTrue(self.u.check_password(nova))
        r = Client().get(link, follow=True)  # token já usado
        self.assertContains(r, "inválido")
        self.assertNotContains(adm.get(reverse("gestao_usuarios")), nova)


class AvisoPendentesTest(TestCase):
    def test_aviso_no_painel_e_no_admin(self):
        admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)
        cadastrar()
        c = Client(); c.force_login(admin)
        for url in (reverse("painel"), reverse("admin:index"), reverse("admin:auth_user_changelist")):
            r = c.get(url)
            self.assertContains(r, "aguardando aprovação", msg_prefix=url)
            self.assertContains(r, reverse("gestao_usuarios"), msg_prefix=url)


class CursoCompartilhadoTest(TestCase):
    def setUp(self):
        from escola.models import RegistroAuditoria
        self.RA = RegistroAuditoria
        self.admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)
        for dados in (DADOS, {**DADOS, "nome": "João Souza", "email": "joao@cps.sp.gov.br", "usuario": "joao"}):
            cadastrar(**dados)
        adm = Client(); adm.force_login(self.admin)
        for u in User.objects.exclude(pk=self.admin.pk):
            adm.post(reverse("aprovar_usuario", args=[u.pk]), {"pode_criar_curso": "on"})
        self.maria = Client(); self.maria.login(username="maria.silva", password=SENHA)
        self.joao = Client(); self.joao.login(username="joao", password=SENHA)

    def enviar(self, c, serie="1 SERIE", hab=HAB):
        return c.post(reverse("importar"), {"arquivos": SimpleUploadedFile("r.xlsx", fabrica.relacao(ALUNOS, serie=serie, hab=hab))},
                      follow=True)

    def test_mesma_habilitacao_de_outro_coordenador_nao_e_vinculada(self):
        self.enviar(self.maria)
        r = self.enviar(self.joao, serie="2 SERIE")
        self.assertContains(r, "não é seu")
        curso = Curso.objects.get()
        self.assertEqual(list(curso.coordenadores.values_list("username", flat=True)), ["maria.silva"])
        self.assertEqual(curso.turmas.count(), 1)

    def test_nome_parecido_com_sufixo_de_outro_coordenador_vira_curso_separado(self):
        """Caso real do vazamento: “… - AMS” (Maria) e “…” (João) NÃO podem ser unidos."""
        self.enviar(self.maria, hab=HAB + " - AMS")
        r = self.enviar(self.joao, hab=HAB)
        self.assertNotContains(r, "não é seu")
        self.assertEqual(Curso.objects.count(), 2)
        dele = User.objects.get(username="joao").cursos_coordenados.get()
        self.assertEqual(dele.habilitacao_nsa, HAB)
        self.assertEqual(dele.turmas.count(), 1)
        da_maria = User.objects.get(username="maria.silva").cursos_coordenados.get()
        self.assertEqual(da_maria.apelidos_nsa, "")          # a grafia dele não foi para o curso dela
        turma_maria = da_maria.turmas.get()
        self.assertIn(self.joao.get(reverse("turma", args=[turma_maria.pk])).status_code, (403, 404))

    def test_um_coordenador_varios_cursos(self):
        self.enviar(self.maria)
        self.enviar(self.maria, hab="INFORMÁTICA - MTEC")
        self.assertEqual(Curso.objects.count(), 2)
        self.assertEqual(User.objects.get(username="maria.silva").cursos_coordenados.count(), 2)

    def test_nao_aprovado_continua_sem_importar(self):
        comum = User.objects.create_user("comum", "c@cps.sp.gov.br", SENHA)
        c = Client(); c.force_login(comum)
        self.assertEqual(c.get(reverse("importar")).status_code, 403)


class SepararTest(TestCase):
    """Desfaz a mistura: alunos sem matrícula + importações do coordenador vão para o curso dele."""

    def setUp(self):
        from datetime import date
        from frequencia.models import Importacao
        self.admin = User.objects.create_superuser("admin", "a@x.com", "x" * 12)
        self.mateus = User.objects.create_user("mateus", "m@cps.sp.gov.br", SENHA)
        self.yuri = Curso.objects.create(nome="DS", habilitacao_nsa="DS - MTEC - AMS", apelidos_nsa="DS - MTEC")
        self.dele = Curso.objects.create(nome="DS2", habilitacao_nsa="DS - MTEC - ANP")
        from escola.models import Aluno, Turma
        self.t = Turma.objects.create(curso=self.yuri, ano=2025, ano_letivo=2026, serie="2 SERIE", nome="TURMA A")
        for rm in ("1", "2"):
            Aluno.objects.create(turma=self.t, rm=rm, nome="A", data_matricula=date(2025, 1, 1))
        for rm in ("11", "12", "13"):
            Aluno.objects.create(turma=self.t, rm=rm, nome="B")
        self.imp = Importacao.objects.create(turma=self.t, tipo="diaria", arquivo_nome="x", arquivo_hash="h",
                                             importado_por=self.mateus, alunos=3)
        self.c = Client(); self.c.force_login(self.admin)

    def test_tela_so_admin(self):
        c = Client(); c.force_login(self.mateus)
        self.assertEqual(c.get(reverse("separar_dados")).status_code, 403)
        self.assertContains(self.c.get(reverse("separar_dados")), "Os números batem")

    def test_mover_alunos_e_importacao(self):
        self.c.post(reverse("mover_alunos", args=[self.t.pk, self.mateus.pk]), {"destino": self.dele.pk})
        self.assertEqual(self.t.alunos.count(), 2)
        nova = self.dele.turmas.get()
        self.assertEqual(sorted(nova.alunos.values_list("rm", flat=True)), ["11", "12", "13"])
        self.imp.refresh_from_db()
        self.assertEqual(self.imp.turma, nova)

    def test_tirar_coordenador_e_mover_grafia(self):
        self.yuri.coordenadores.add(self.mateus)
        self.c.post(reverse("tirar_coordenador", args=[self.yuri.pk, self.mateus.pk]))
        self.assertFalse(self.yuri.coordenadores.exists())
        self.c.post(reverse("mover_grafia", args=[self.yuri.pk]), {"grafia": "DS - MTEC", "destino": self.dele.pk})
        self.yuri.refresh_from_db(); self.dele.refresh_from_db()
        self.assertEqual(self.yuri.apelidos_nsa, "")
        self.assertIn("DS - MTEC", self.dele.grafias())


    # --- dono do curso / importação fora do lugar ---
    def test_dono_do_curso_nao_e_candidato_e_importacao_fora_do_lugar_volta(self):
        from escola.models import Turma
        from frequencia.models import Importacao
        dono = User.objects.create_user("dono", "d@cps.sp.gov.br", SENHA)
        self.yuri.coordenadores.add(dono)
        meu = Importacao.objects.create(turma=self.t, tipo="diaria", arquivo_nome="meu.xlsx", arquivo_hash="h2",
                                        importado_por=dono, alunos=2)
        r = self.c.get(reverse("separar_dados"))
        self.assertNotContains(r, "Importações de <strong>dono</strong>")
        self.assertEqual(self.c.post(reverse("mover_alunos", args=[self.t.pk, dono.pk]), {"destino": self.dele.pk}).status_code, 403)
        # após o Mateus ser movido, a importação do dono ficou na turma do Mateus por engano
        self.dele.coordenadores.add(self.mateus)
        nova = Turma.objects.create(curso=self.dele, ano=2025, ano_letivo=2026, serie="2 SERIE", nome="TURMA A")
        meu.turma = nova; meu.save()
        self.assertContains(self.c.get(reverse("separar_dados")), "meu.xlsx")
        self.c.post(reverse("devolver_importacao", args=[meu.pk]))
        meu.refresh_from_db()
        self.assertEqual(meu.turma, self.t)
