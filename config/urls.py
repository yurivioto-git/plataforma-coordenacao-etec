from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path

from buscaativa.views import evidencia, registrar_contato
from escola import contatos, views as escola, views_arquivo as arquivo
from escola.primeiro_acesso import primeiro_acesso
from contas import separar as contas_separar, views as contas
from contas.forms import LoginForm
from frequencia import views as frequencia
from mencoes import views as mencoes

admin.site.site_header = "Plataforma da Coordenação – Administração"
admin.site.site_title = "Coordenação"

urlpatterns = [
    path("", escola.painel, name="painel"),
    path("turmas/<int:pk>/", escola.turma, name="turma"),
    path("arquivadas/", arquivo.arquivadas, name="arquivadas"),
    path("turmas/<int:pk>/arquivar/", arquivo.arquivar, name="arquivar_turma"),
    path("turmas/<int:pk>/reabrir/", arquivo.reabrir, name="reabrir_turma"),
    path("alunos/<int:pk>/", escola.aluno, name="aluno"),
    path("alunos/<int:aluno_id>/contato/", registrar_contato, name="registrar_contato"),
    path("alunos/<int:aluno_id>/familia/", contatos.adicionar, name="contato_familia_adicionar"),
    path("familia/<int:pk>/editar/", contatos.editar, name="contato_familia_editar"),
    path("familia/<int:pk>/remover/", contatos.remover, name="contato_familia_remover"),
    path("turmas/<int:pk>/planilha-mencoes.xlsx", mencoes.planilha_turma, name="planilha_mencoes"),
    path("importar/mencoes/<int:pk>/", mencoes.detalhe_importacao, name="detalhe_importacao_mencoes"),
    path("importar/mencoes/<int:pk>/conferida/", mencoes.marcar_conferida, name="marcar_conferida_mencoes"),
    path("importar/mencoes/<int:pk>/aluno/<int:aluno_id>/", mencoes.lancar_aluno, name="lancar_mencoes_aluno"),
    path("pendencias-mencoes/<int:pk>/associar/", mencoes.associar_rm, name="associar_rm_mencoes"),
    path("pendencias-mencoes/<int:pk>/lancar/", mencoes.lancar_celula, name="lancar_celula_mencoes"),
    path("turmas/<int:pk>/mencoes/", mencoes.apresentacao, name="apresentacao_mencoes"),
    path("turmas/<int:pk>/relatorio-mencoes.pdf", mencoes.relatorio_pdf, name="relatorio_mencoes"),
    path("turmas/<int:pk>/mencoes/<int:bimestre>/conferencia/", mencoes.conferencia, name="conferencia_mencoes"),
    path("busca-ativa/evidencia/", evidencia, name="evidencia"),
    path("alertas/", frequencia.alertas_view, name="alertas"),
    path("importar/", frequencia.importar_view, name="importar"),
    path("primeiro-acesso/", primeiro_acesso, name="primeiro_acesso"),
    path("contas/login/", auth_views.LoginView.as_view(authentication_form=LoginForm), name="login"),
    path("contas/logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("contas/senha/alterar/", auth_views.PasswordChangeView.as_view(), name="password_change"),
    path("contas/senha/alterada/", auth_views.PasswordChangeDoneView.as_view(), name="password_change_done"),
    path("contas/redefinir/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(),
         name="password_reset_confirm"),
    path("contas/redefinida/", auth_views.PasswordResetCompleteView.as_view(), name="password_reset_complete"),
    path("cadastre-se/", contas.cadastro, name="cadastro"),
    path("contas/esqueci-a-senha/", contas.esqueci_senha, name="esqueci_senha"),
    path("gestao/usuarios/", contas.gestao, name="gestao_usuarios"),
    path("gestao/usuarios/<int:pk>/aprovar/", contas.aprovar, name="aprovar_usuario"),
    path("gestao/usuarios/<int:pk>/recusar/", contas.recusar, name="recusar_usuario"),
    path("gestao/usuarios/<int:pk>/ativar/", contas.alternar_ativo, name="alternar_usuario"),
    path("gestao/usuarios/<int:pk>/link-senha/", contas.link_senha, name="link_senha_usuario"),
    path("gestao/separar/", contas_separar.separar, name="separar_dados"),
    path("gestao/separar/curso/<int:curso_id>/tirar/<int:user_id>/", contas_separar.tirar_coordenador, name="tirar_coordenador"),
    path("gestao/separar/curso/<int:curso_id>/grafia/", contas_separar.mover_grafia, name="mover_grafia"),
    path("gestao/separar/turma/<int:turma_id>/<int:user_id>/", contas_separar.mover_alunos, name="mover_alunos"),
    path("gestao/separar/importacao/<int:imp_id>/devolver/", contas_separar.devolver_importacao, name="devolver_importacao"),
    path("admin/", admin.site.urls),
]
