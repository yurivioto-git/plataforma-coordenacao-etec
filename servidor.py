"""Sobe a plataforma em produção no Windows (sem IIS): python servidor.py"""
import os

from waitress import serve

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.core.wsgi import get_wsgi_application  # noqa: E402
from django.contrib.staticfiles.handlers import StaticFilesHandler  # noqa: E402

if __name__ == "__main__":
    porta = int(os.environ.get("PORTA", "8000"))
    print(f"Plataforma da Coordenação em http://0.0.0.0:{porta}  (Ctrl+C para parar)")
    serve(StaticFilesHandler(get_wsgi_application()), host="0.0.0.0", port=porta, threads=8)
