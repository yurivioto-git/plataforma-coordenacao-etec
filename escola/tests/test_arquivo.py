from datetime import timedelta

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from buscaativa.models import Contato
from escola.models import Aluno, Curso, RegistroAuditoria, Turma
from frequencia.models import Alerta
from frequencia.servicos import importar
from frequencia.tests import fabrica


class ArquivamentoTest(TestCase):
    def setUp(self):
        self.coord = User.objects.create_user("coord", password="x" * 12)
        self.curso = Curso.objects.create(nome="DS AMS", habilitacao_nsa=fabrica.HAB)
        self.curso.coordenadores.add(self.coord)
        # 2026: 3ª série (turma final) e 1ª série; 2027: nova 1ª série
        importar(fabrica.relacao([("90001", "ALUNA FICTICIA UM", 100, 40)], serie="3 SERIE", ano=2024, letivo=2026),
                 "a.xlsx", self.coord)
        importar(fabrica.relacao([("90001", "ALUNA FICTICIA UM", 100, 40)], serie="1 SERIE", ano=2026), "b.xlsx", self.coord)
        self.t3 = Turma.objects.get(serie="3 SERIE")
        self.t1 = Turma.objects.get(serie="1 SERIE")

    def test_virada_arquiva_turmas_do_ano_anterior(self):
        self.assertTrue(Alerta.objects.filter(aluno__turma=self.t3, resolvido_em=None).exists())
        importar(fabrica.relacao([("90001", "ALUNA FICTICIA UM", 100, 1)], serie="2 SERIE", ano=2026, letivo=2027),
                 "c.xlsx", self.coord)
        self.t3.refresh_from_db(); self.t1.refresh_from_db()
        self.assertTrue(self.t3.arquivada and self.t1.arquivada)
        self.assertFalse(Alerta.objects.filter(aluno__turma__in=[self.t1, self.t3], resolvido_em=None).exists())
        # alunos continuam existindo; formandos viram Concluído
        self.assertEqual(Aluno.objects.get(turma=self.t3).situacao, Aluno.Situacao.CONCLUIDO)
        self.assertEqual(Aluno.objects.get(turma=self.t1).situacao, Aluno.Situacao.ATIVO)
        self.assertTrue(RegistroAuditoria.objects.filter(acao="turma arquivada").exists())

    def test_importar_em_turma_arquivada_bloqueia(self):
        importar(fabrica.relacao([("90001", "ALUNA FICTICIA UM", 100, 1)], serie="2 SERIE", ano=2026, letivo=2027),
                 "c.xlsx", self.coord)
        with self.assertRaises(PermissionError):
            importar(fabrica.relacao([("90001", "ALUNA FICTICIA UM", 100, 2)], serie="1 SERIE", ano=2026), "d.xlsx", self.coord)

    def test_contato_em_turma_arquivada_bloqueado_e_reabrir(self):
        self.client.force_login(self.coord)
        aluno = Aluno.objects.get(turma=self.t1)
        from escola.arquivo import arquivar_turma
        arquivar_turma(self.t1, self.coord, "teste")
        url = reverse("registrar_contato", args=[aluno.pk])
        dados = {"data": timezone.localtime().strftime("%Y-%m-%dT%H:%M"), "canal": "telefone", "resultado": "sem_resposta"}
        self.client.post(url, dados, HTTP_REFERER=reverse("aluno", args=[aluno.pk]))
        self.assertEqual(Contato.objects.count(), 0)
        self.assertEqual(self.client.get(reverse("aluno", args=[aluno.pk])).status_code, 200)
        self.assertContains(self.client.get(reverse("arquivadas")), "1ª série")
        self.assertContains(self.client.get(reverse("turma", args=[self.t1.pk])), "somente consulta")
        self.client.post(reverse("reabrir_turma", args=[self.t1.pk]))
        self.t1.refresh_from_db()
        self.assertFalse(self.t1.arquivada)
        self.client.post(url, dados)
        self.assertEqual(Contato.objects.count(), 1)

    def test_painel_so_turmas_em_andamento_e_trajetoria(self):
        importar(fabrica.relacao([("90001", "ALUNA FICTICIA UM", 100, 1)], serie="2 SERIE", ano=2026, letivo=2027),
                 "c.xlsx", self.coord)
        self.client.force_login(self.coord)
        r = self.client.get(reverse("painel"))
        self.assertEqual([t.pk for c in r.context["cursos"] for t in c["turmas"]], [Turma.objects.get(serie="2 SERIE").pk])
        novo = Aluno.objects.get(turma__serie="2 SERIE")
        r = self.client.get(reverse("aluno", args=[novo.pk]))
        self.assertEqual(len(r.context["trajetoria"]), 2)  # mesmo RM na 1ª e 3ª séries (teste fictício)

    def test_arquivar_manual_exige_coordenador(self):
        outro = User.objects.create_user("outro", password="x" * 12)
        self.client.force_login(outro)
        self.assertEqual(self.client.post(reverse("arquivar_turma", args=[self.t1.pk])).status_code, 404)
        self.client.force_login(self.coord)
        self.client.post(reverse("arquivar_turma", args=[self.t1.pk]))
        self.t1.refresh_from_db()
        self.assertTrue(self.t1.arquivada)
