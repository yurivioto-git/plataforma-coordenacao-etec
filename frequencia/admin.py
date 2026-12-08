from django.contrib import admin

from .models import Alerta, Importacao


@admin.register(Importacao)
class ImportacaoAdmin(admin.ModelAdmin):
    list_display = ["importado_em", "tipo", "turma", "arquivo_nome", "alunos", "registros", "importado_por"]
    list_filter = ["tipo", "turma__curso"]


@admin.register(Alerta)
class AlertaAdmin(admin.ModelAdmin):
    list_display = ["aluno", "tipo", "detalhe", "criado_em", "resolvido_em"]
    list_filter = ["tipo", "aluno__turma__curso"]
