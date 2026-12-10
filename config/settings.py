"""Configurações da Plataforma da Coordenação de Curso (Etec).

Valores sensíveis vêm de variáveis de ambiente ou do arquivo .env (não versionado).
"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _carregar_env(caminho):
    if caminho.exists():
        for linha in caminho.read_text(encoding="utf-8").splitlines():
            linha = linha.strip()
            if linha and not linha.startswith("#") and "=" in linha:
                chave, valor = linha.split("=", 1)
                os.environ.setdefault(chave.strip(), valor.strip())


_carregar_env(BASE_DIR / ".env")

def _chave_secreta():
    """Usa SECRET_KEY do ambiente; senão gera uma e guarda junto do banco (pasta dados/)."""
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    arquivo = Path(os.environ.get("DB_PATH", BASE_DIR / "dados" / "x")).parent / "secret_key.txt"
    try:
        if arquivo.exists():
            return arquivo.read_text().strip()
        import secrets
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        chave = secrets.token_urlsafe(50)
        arquivo.write_text(chave)
        return chave
    except OSError:
        return "dev-inseguro-defina-SECRET_KEY"


SECRET_KEY = _chave_secreta()
DEBUG = os.environ.get("DEBUG", "0") == "1"
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "escola",
    "frequencia",
    "buscaativa",
    "mencoes",
    "contas",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    "escola.arquivo.TratarTurmaArquivada",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "escola.contexto.primeiro_acesso",
                "contas.contexto.pendencias",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Banco: SQLite por padrão (um arquivo, fácil de copiar no backup).
# Para PostgreSQL, defina DATABASE_ENGINE=postgresql e as variáveis DB_*.
if os.environ.get("DATABASE_ENGINE") == "postgresql":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ.get("DB_NAME", "coordenacao"),
            "USER": os.environ.get("DB_USER", "coordenacao"),
            "PASSWORD": os.environ.get("DB_PASSWORD", ""),
            "HOST": os.environ.get("DB_HOST", "localhost"),
            "PORT": os.environ.get("DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": Path(os.environ.get("DB_PATH", BASE_DIR / "dados" / "coordenacao.sqlite3")),
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Cadastro autônomo de coordenadores: só e-mails destes domínios (separados por vírgula; vazio = qualquer).
CADASTRO_DOMINIOS_EMAIL = [d.strip().lower() for d in os.environ.get("CADASTRO_DOMINIOS", "cps.sp.gov.br").split(",") if d.strip()]
AUTHENTICATION_BACKENDS = ["contas.backends.ModelBackendComAvisos"]
PASSWORD_RESET_TIMEOUT = 24 * 60 * 60  # links de redefinição gerados pelo admin valem 1 dia

LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "painel"
LOGOUT_REDIRECT_URL = "login"

# LGPD: sessão curta e cookies protegidos.
SESSION_COOKIE_AGE = int(os.environ.get("SESSION_MINUTOS", "60")) * 60
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_SAVE_EVERY_REQUEST = True
SESSION_COOKIE_HTTPONLY = True
SECURE = os.environ.get("HTTPS", "0") == "1"
SESSION_COOKIE_SECURE = SECURE
CSRF_COOKIE_SECURE = SECURE
if SECURE:
    # Atrás do proxy do Coolify (Traefik/Caddy), que termina o HTTPS.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_HSTS_SECONDS = 3600

# Regras de alerta (ajustáveis por variável de ambiente).
ALERTA_FREQUENCIA_MINIMA = float(os.environ.get("ALERTA_FREQUENCIA_MINIMA", "80"))
ALERTA_DIAS_CONSECUTIVOS = int(os.environ.get("ALERTA_DIAS_CONSECUTIVOS", "3"))
PRAZO_BUSCA_ATIVA_HORAS = int(os.environ.get("PRAZO_BUSCA_ATIVA_HORAS", "48"))
NOME_ESCOLA = os.environ.get("NOME_ESCOLA", "Etec Jales")
