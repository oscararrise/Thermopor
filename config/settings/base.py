import os
from pathlib import Path
BASE_DIR = Path(__file__).resolve().parents[2]
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY","development-only-not-for-production")
DEBUG = False
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS","localhost,127.0.0.1").split(",")
INSTALLED_APPS = ["django.contrib.admin","django.contrib.auth","django.contrib.contenttypes","django.contrib.sessions","django.contrib.messages","django.contrib.staticfiles","apps.erp"]
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware","django.contrib.sessions.middleware.SessionMiddleware","django.middleware.common.CommonMiddleware","django.middleware.csrf.CsrfViewMiddleware","django.contrib.auth.middleware.AuthenticationMiddleware","django.contrib.messages.middleware.MessageMiddleware","django.middleware.clickjacking.XFrameOptionsMiddleware"]
ROOT_URLCONF = "config.urls"
TEMPLATES = [{"BACKEND":"django.template.backends.django.DjangoTemplates","DIRS":[BASE_DIR/"templates"],"APP_DIRS":True,"OPTIONS":{"context_processors":["django.template.context_processors.request","django.contrib.auth.context_processors.auth","django.contrib.messages.context_processors.messages"]}}]
WSGI_APPLICATION="config.wsgi.application"
ASGI_APPLICATION="config.asgi.application"
DATABASES={"default":{"ENGINE":"django.db.backends.sqlite3","NAME":BASE_DIR/"db.sqlite3","OPTIONS":{"timeout":20}}}
if os.environ.get("DB_ENGINE")=="postgresql":
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        import dj_database_url
        from django.core.exceptions import ImproperlyConfigured

        DATABASES = {"default": dj_database_url.parse(database_url, conn_max_age=0)}
        if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
            raise ImproperlyConfigured("DATABASE_URL debe apuntar a PostgreSQL.")
        # Managed PostgreSQL requires TLS; retain stronger explicit settings.
        options = DATABASES["default"].setdefault("OPTIONS", {})
        options.setdefault("sslmode", "require")
        if options["sslmode"] not in ("require", "verify-ca", "verify-full"):
            raise ImproperlyConfigured("DATABASE_URL debe exigir TLS.")
    else:
        DATABASES={"default":{"ENGINE":"django.db.backends.postgresql","NAME":os.environ["DB_NAME"],"USER":os.environ["DB_USER"],"PASSWORD":os.environ["DB_PASSWORD"],"HOST":os.environ.get("DB_HOST","localhost"),"PORT":os.environ.get("DB_PORT","5432")}}
AUTH_USER_MODEL="erp.CustomUser"
AUTH_PASSWORD_VALIDATORS=[{"NAME":"django.contrib.auth.password_validation."+n} for n in ("UserAttributeSimilarityValidator","MinimumLengthValidator","CommonPasswordValidator","NumericPasswordValidator")]
LANGUAGE_CODE="es-co"
TIME_ZONE="America/Bogota"
USE_TZ=True
USE_I18N=True
STATIC_URL="/static/"
STATIC_ROOT=BASE_DIR/"staticfiles"
STATICFILES_DIRS=[BASE_DIR/"static"]
DEFAULT_AUTO_FIELD="django.db.models.BigAutoField"
LOGIN_URL="login"
LOGIN_REDIRECT_URL="dashboard"
LOGOUT_REDIRECT_URL="login"
CSRF_FAILURE_VIEW = "apps.erp.session_views.csrf_failure"
DATA_UPLOAD_MAX_MEMORY_SIZE=6*1024*1024

INSTALLED_APPS += ["axes"]
MIDDLEWARE += ["axes.middleware.AxesMiddleware", "apps.erp.access.BusinessAccess"]
AUTHENTICATION_BACKENDS = ["axes.backends.AxesStandaloneBackend","django.contrib.auth.backends.ModelBackend"]
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = 1
AXES_LOCKOUT_PARAMETERS = [["username","ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_ENABLE_ACCESS_FAILURE_LOG = True
AXES_LOCKOUT_TEMPLATE = "registration/locked.html"
FILE_UPLOAD_MAX_MEMORY_SIZE = 6*1024*1024
SESSION_COOKIE_HTTPONLY = True
X_FRAME_OPTIONS = "DENY"
