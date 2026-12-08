from django.contrib import admin

from .models import Contato


@admin.register(Contato)
class ContatoAdmin(admin.ModelAdmin):
    list_display = ["aluno", "data", "canal", "resultado", "registrado_por"]
    list_filter = ["canal", "resultado", "aluno__turma__curso"]
