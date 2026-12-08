@echo off
REM Instalação no servidor Windows da Etec (rodar uma vez, na pasta do projeto)
python -m venv .venv
call .venv\Scripts\activate
pip install -r requirements.txt
if not exist .env copy .env.exemplo .env
python -c "import secrets;print('Gere uma SECRET_KEY e cole no .env:', secrets.token_urlsafe(50))"
python manage.py migrate
python manage.py collectstatic --noinput
echo.
echo Agora crie o seu usuario administrador:
python manage.py createsuperuser
