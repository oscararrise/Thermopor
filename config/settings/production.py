from .base import *
from django.core.exceptions import ImproperlyConfigured
if not os.environ.get("DJANGO_SECRET_KEY") or len(SECRET_KEY)<50:
    raise ImproperlyConfigured("Configure DJANGO_SECRET_KEY segura.")
if os.environ.get("DB_ENGINE")!="postgresql" or "*" in ALLOWED_HOSTS or not os.environ.get("DJANGO_ALLOWED_HOSTS"):
    raise ImproperlyConfigured("Configure PostgreSQL y hosts explícitos.")
SECURE_SSL_REDIRECT=True
SESSION_COOKIE_SECURE=True
CSRF_COOKIE_SECURE=True
SECURE_HSTS_SECONDS=31536000
