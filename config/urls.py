from django.contrib import admin
from django.urls import include, path

from buscaativa.views import registrar_contato
from escola import contatos, views as escola
from escola.primeiro_acesso import primeiro_acesso
from frequencia import views as frequencia
from mencoes import views as mencoes

admin.site.site_header = "Plataforma da Coordenação – Administração"
admin.site.site_title = "Coordenação"

urlpatterns = [
    path("", escola.painel, name="painel"),
    path("turmas/<int:pk>/", escola.turma, name="turma"),
    path("alunos/<int:pk>/", escola.aluno, name="aluno"),
    path("alunos/<int:aluno_id>/contato/", registrar_contato, name="registrar_contato"),
    path("alunos/<int:aluno_id>/familia/", contatos.adicionar, name="contato_familia_adicionar"),
    path("familia/<int:pk>/editar/", contatos.editar, name="contato_familia_editar"),
    path("familia/<int:pk>/remover/", contatos.remover, name="contato_familia_remover"),
    path("turmas/<int:pk>/planilha-mencoes.xlsx", mencoes.planilha_turma, name="planilha_mencoes"),
    path("importar/mencoes/<int:pk>/", mencoes.detalhe_importacao, name="detalhe_importacao_mencoes"),
    path("importar/mencoes/<int:pk>/aluno/<int:aluno_id>/", mencoes.lancar_aluno, name="lancar_mencoes_aluno"),
    path("pendencias-mencoes/<int:pk>/associar/", mencoes.associar_rm, name="associar_rm_mencoes"),
    path("pendencias-mencoes/<int:pk>/lancar/", mencoes.lancar_celula, name="lancar_celula_mencoes"),
    path("turmas/<int:pk>/mencoes/", mencoes.apresentacao, name="apresentacao_mencoes"),
    path("turmas/<int:pk>/relatorio-mencoes.pdf", mencoes.relatorio_pdf, name="relatorio_mencoes"),
    path("alertas/", frequencia.alertas_view, name="alertas"),
    path("importar/", frequencia.importar_view, name="importar"),
    path("primeiro-acesso/", primeiro_acesso, name="primeiro_acesso"),
    path("contas/", include("django.contrib.auth.urls")),
    path("admin/", admin.site.urls),
]
