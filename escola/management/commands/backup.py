"""Cópia de segurança do banco SQLite (para o Agendador de Tarefas, 1x por dia).

Uso:  python manage.py backup "D:\\Backups\\coordenacao" --manter 30
"""
import sqlite3
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone


class Command(BaseCommand):
    help = "Copia o banco SQLite para uma pasta, mantendo as N cópias mais recentes."

    def add_arguments(self, parser):
        parser.add_argument("pasta")
        parser.add_argument("--manter", type=int, default=30)

    def handle(self, pasta, manter, **_):
        db = settings.DATABASES["default"]
        if db["ENGINE"] != "django.db.backends.sqlite3":
            raise CommandError("Para PostgreSQL use pg_dump.")
        destino = Path(pasta)
        destino.mkdir(parents=True, exist_ok=True)
        arquivo = destino / f"coordenacao-{timezone.localtime():%Y%m%d-%H%M}.sqlite3"
        origem = sqlite3.connect(db["NAME"])
        copia = sqlite3.connect(arquivo)
        with copia:
            origem.backup(copia)
        copia.close()
        origem.close()
        antigos = sorted(destino.glob("coordenacao-*.sqlite3"))[:-manter]
        for a in antigos:
            a.unlink()
        self.stdout.write(self.style.SUCCESS(f"Backup salvo em {arquivo} ({len(antigos)} antigo(s) removido(s))."))
