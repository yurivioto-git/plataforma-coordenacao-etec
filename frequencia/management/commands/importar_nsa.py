"""Importa todas as exportações do NSA de uma pasta (para o Agendador de Tarefas).

Uso:  python manage.py importar_nsa "C:\\...\\01_Entradas"
Arquivos já importados (mesmo conteúdo) são ignorados. Os arquivos não são apagados.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from frequencia import nsa
from frequencia.servicos import CursoNaoCadastrado, importar


class Command(BaseCommand):
    help = "Importa exportações de faltas do NSA (.xlsx) de uma pasta."

    def add_arguments(self, parser):
        parser.add_argument("pasta")
        parser.add_argument("--criar-curso", action="store_true",
                            help="Cadastra automaticamente cursos ainda desconhecidos.")

    def handle(self, pasta, criar_curso=False, **_):
        raiz = Path(pasta)
        if not raiz.is_dir():
            raise CommandError(f"Pasta não encontrada: {raiz}")
        arquivos = sorted(p for p in raiz.rglob("*.xlsx") if not p.name.startswith("~$"))
        novos = repetidos = erros = 0
        for arq in arquivos:
            try:
                imp, repetido = importar(arq.read_bytes(), arq.name, criar_curso=criar_curso)
            except (nsa.FormatoInvalido, CursoNaoCadastrado) as e:
                erros += 1
                self.stderr.write(f"[ignorado] {arq.name}: {e}")
                continue
            if repetido:
                repetidos += 1
            else:
                novos += 1
                self.stdout.write(f"[ok] {arq.name}: {imp.get_tipo_display()} – {imp.turma} – {imp.alunos} alunos")
        self.stdout.write(self.style.SUCCESS(
            f"Concluído: {novos} novo(s), {repetidos} já importado(s), {erros} ignorado(s)."))
