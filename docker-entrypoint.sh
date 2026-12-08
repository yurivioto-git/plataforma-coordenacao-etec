#!/bin/sh
set -e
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
exec python servidor.py
