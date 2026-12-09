#!/bin/sh
set -e
# Cópia de segurança antes de aplicar migrações (mantém as 10 últimas).
if [ -f "$DB_PATH" ]; then python manage.py backup /app/dados/backups --manter 10 || true; fi
python manage.py migrate --noinput
# Cria o administrador na primeira subida, se as variáveis existirem.
if [ -n "$ADMIN_USUARIO" ] && [ -n "$ADMIN_SENHA" ]; then
python manage.py shell -c "
import os
from django.contrib.auth.models import User
u=os.environ['ADMIN_USUARIO']
if not User.objects.filter(username=u).exists():
    User.objects.create_superuser(u, os.environ.get('ADMIN_EMAIL',''), os.environ['ADMIN_SENHA']); print('Administrador criado:', u)
"
fi
python manage.py shell -c "
from escola.primeiro_acesso import precisa_configurar, codigo_atual
if precisa_configurar(): print('='*60); print('CÓDIGO DE PRIMEIRO ACESSO:', codigo_atual()); print('Abra /primeiro-acesso/ no navegador para criar o administrador.'); print('='*60)
"
exec python servidor.py
