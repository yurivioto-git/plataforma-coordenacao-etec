from django.contrib import admin

from .models import Aluno, ContatoResponsavel, Curso, RegistroAuditoria, Turma


class ContatoResponsavelInline(admin.TabularInline):
    model = ContatoResponsavel
    extra = 0


@admin.register(Curso)
class CursoAdmin(admin.ModelAdmin):
    list_display = ["nome", "habilitacao_nsa"]
    fields = ["nome", "habilitacao_nsa", "apelidos_nsa", "coordenadores", "leitores"]
    filter_horizontal = ["coordenadores", "leitores"]


@admin.register(Turma)
class TurmaAdmin(admin.ModelAdmin):
    list_display = ["__str__", "curso", "ano", "ano_letivo"]
    list_filter = ["curso", "ano_letivo"]


@admin.register(Aluno)
class AlunoAdmin(admin.ModelAdmin):
    list_display = ["nome", "rm", "turma", "situacao"]
    list_filter = ["turma__curso", "turma__ano", "turma", "situacao"]
    search_fields = ["nome", "rm"]
    list_editable = ["situacao"]
    inlines = [ContatoResponsavelInline]


@admin.register(RegistroAuditoria)
class RegistroAuditoriaAdmin(admin.ModelAdmin):
    list_display = ["quando", "usuario", "acao", "aluno", "detalhe"]
    list_filter = ["acao", "usuario"]
    readonly_fields = [f.name for f in RegistroAuditoria._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
