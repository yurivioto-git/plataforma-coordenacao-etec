from django.contrib import admin

from .models import Perfil


@admin.register(Perfil)
class PerfilAdmin(admin.ModelAdmin):
    list_display = ["user", "status", "curso_informado", "pode_criar_curso", "solicitado_em"]
    list_filter = ["status"]
