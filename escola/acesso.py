"""Regras de visibilidade por curso (multi-curso)."""
from django.core.exceptions import PermissionDenied

from .models import Aluno, Curso, Turma


def cursos_visiveis(user):
    if user.is_superuser:
        return Curso.objects.all()
    return (Curso.objects.filter(coordenadores=user) | Curso.objects.filter(leitores=user)).distinct()


def cursos_gerenciaveis(user):
    if user.is_superuser:
        return Curso.objects.all()
    return Curso.objects.filter(coordenadores=user)


def turmas_visiveis(user):
    return Turma.objects.filter(curso__in=cursos_visiveis(user))


def alunos_visiveis(user):
    return Aluno.objects.filter(turma__curso__in=cursos_visiveis(user))


def exigir_curso(user, curso, gerenciar=False):
    qs = cursos_gerenciaveis(user) if gerenciar else cursos_visiveis(user)
    if not qs.filter(pk=curso.pk).exists():
        raise PermissionDenied("Você não tem acesso a este curso.")


def pode_criar_curso(user):
    """Coordenador aprovado pelo admin pode criar o curso na primeira importação do NSA."""
    if user.is_superuser:
        return True
    perfil = getattr(user, "perfil", None)
    return bool(perfil and perfil.status == "aprovado" and perfil.pode_criar_curso)


def pode_importar(user):
    return pode_criar_curso(user) or cursos_gerenciaveis(user).exists()
