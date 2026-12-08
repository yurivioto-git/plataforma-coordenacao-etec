from django.contrib import admin

from .models import Aluno, Curso, RegistroAuditoria, Turma


@admin.register(Curso)
class CursoAdmin(admin.ModelAdmin):
    list_display = ["nome", "habilitacao_nsa"]
    filter_horizontal = ["coordenadores", "leitores"]


@admin.register(Turma)
class TurmaAdmin(admin.ModelAdmin):
    list_display = ["__str__", "curso", "ano"]
    list_filter = ["curso", "ano"]


@admin.register(Aluno)
class AlunoAdmin(admin.ModelAdmin):
    list_display = ["nome", "rm", "turma", "situacao", "telefone_responsavel"]
    list_filter = ["turma__curso", "turma__ano", "turma", "situacao"]
    search_fields = ["nome", "rm"]
    list_editable = ["situacao", "telefone_responsavel"]


@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    list_display = ["quando", "usuario", "acao", "aluno", "detalhe"]
    list_filter = ["acao", "usuario"]
    readonly_fields = [f.name for f in RegistroAuditoria._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
