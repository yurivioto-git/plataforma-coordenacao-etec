# Imagem para Coolify / Docker. Dados ficam no volume /app/dados (montar como volume persistente!).
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORTA=8000 DB_PATH=/app/dados/coordenacao.sqlite3
WORKDIR /app
# OCR do PDF de Resultados (menções), que o NSA gera como imagem escaneada.
RUN apt-get update && apt-get install -y --no-install-recommends poppler-utils tesseract-ocr tesseract-ocr-por \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN SECRET_KEY=build python manage.py collectstatic --noinput && mkdir -p /app/dados
VOLUME ["/app/dados"]
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,sys;sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/contas/login/').status==200 else 1)"
CMD ["sh", "docker-entrypoint.sh"]
