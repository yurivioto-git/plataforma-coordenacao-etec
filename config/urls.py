from django.contrib import admin
from django.urls import include, path

from buscaativa.views import registrar_contato
from escola import views as escola
from escola.primeiro_acesso import primeiro_acesso
from frequencia import views as frequencia

admin.site.site_header = "Plataforma da Coordenação – Administração"
admin.site.site_title = "Coordenação"

urlpatterns = [
    path("", escola.painel, name="painel"),
    path("turmas/<int:pk>/", escola.turma, name="turma"),
    path("alunos/<int:pk>/", escola.aluno, name="aluno"),
    path("alunos/<int:aluno_id>/contato/", registrar_contato, name="registrar_contato"),
    path("alertas/", frequencia.alertas_view, name="alertas"),
    path("importar/", frequencia.importar_view, name="importar"),
    path("primeiro-acesso/", primeiro_acesso, name="primeiro_acesso"),
    path("contas/", include("django.contrib.auth.urls")),
    path("admin/", admin.site.urls),
]
