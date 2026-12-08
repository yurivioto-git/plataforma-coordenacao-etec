@echo off
chcp 65001 >nul
REM Agendar no Agendador de Tarefas do Windows (ex.: seg e qui 7h).
REM Ajuste as duas pastas abaixo.
cd /d %~dp0
call .venv\Scripts\activate
python manage.py importar_nsa "C:\Etec-Jales\Coordenação AMS - DS\2027\01_Entradas"
python manage.py backup "C:\Etec-Jales\Coordenação AMS - DS\2027\backups-plataforma" --manter 30
