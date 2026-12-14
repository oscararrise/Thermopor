from .base import *
from django.core.exceptions import ImproperlyConfigured

if not os.environ.get("DJANGO_SECRET_KEY") or len(SECRET_KEY) < 50:
    raise ImproperlyConfigured("Configure DJANGO_SECRET_KEY segura.")

# Render provides the actual assigned domain (including any suffix).
render_hostname = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
ALLOWED_HOSTS = [
    host.strip() for host in os.environ.get("DJANGO_ALLOWED_HOSTS", "").split(",")
    if host.strip()
]
if render_hostname and render_hostname not in ALLOWED_HOSTS:
    ALLOWED_HOSTS.append(render_hostname)
if (
    DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql"
    or not ALLOWED_HOSTS
    or any(host == "*" or host.startswith(".") for host in ALLOWED_HOSTS)
):
    raise ImproperlyConfigured("Configure PostgreSQL y hosts explícitos.")

MIDDLEWARE = [
    MIDDLEWARE[0], "whitenoise.middleware.WhiteNoiseMiddleware", *MIDDLEWARE[1:]
]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"},
}
CSRF_TRUSTED_ORIGINS = [f"https://{host}" for host in ALLOWED_HOSTS]
if render_hostname:
    # Render terminates TLS and forwards the original scheme.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

SECURE_SSL_REDIRECT = True
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
