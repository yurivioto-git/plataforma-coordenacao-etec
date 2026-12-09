from django.contrib import admin

from .models import ImportacaoMencoes, Mencao, PendenciaMencoes, ResumoMencoes, RiscoMencoes


@admin.register(ImportacaoMencoes)
class ImportacaoMencoesAdmin(admin.ModelAdmin):
    list_display = ("turma", "ano_letivo", "bimestre", "alunos", "importado_em", "importado_por")
    list_filter = ("ano_letivo", "bimestre", "turma__curso")
    readonly_fields = ("arquivo_hash",)


@admin.register(Mencao)
class MencaoAdmin(admin.ModelAdmin):
    list_display = ("aluno", "ano_letivo", "bimestre", "componente", "valor")
    list_filter = ("ano_letivo", "bimestre", "valor", "aluno__turma")
    search_fields = ("aluno__nome", "aluno__rm", "componente")


@admin.register(RiscoMencoes)
class RiscoMencoesAdmin(admin.ModelAdmin):
    list_display = ("aluno", "ano_letivo", "bimestre", "quantidade_i", "nivel")
    list_filter = ("nivel", "bimestre", "aluno__turma")


@admin.register(PendenciaMencoes)
class PendenciaMencoesAdmin(admin.ModelAdmin):
    list_display = ("importacao", "tipo", "rm_lido", "componente", "resolvida_em")
    list_filter = ("tipo",)


@admin.register(ResumoMencoes)
class ResumoMencoesAdmin(admin.ModelAdmin):
    list_display = ("turma", "ano_letivo", "bimestre", "componente", "mb", "b", "r", "i")
    list_filter = ("ano_letivo", "bimestre", "turma")
