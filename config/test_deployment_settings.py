import os
import subprocess
import sys
import unittest


class DeploymentSettingsTests(unittest.TestCase):
    def run_settings(self, module, expression, **settings):
        env = os.environ.copy()
        for key in ("DATABASE_URL", "DB_ENGINE", "DB_NAME", "DB_USER",
                    "DB_PASSWORD", "DB_HOST", "DB_PORT", "DJANGO_SECRET_KEY",
                    "DJANGO_ALLOWED_HOSTS", "RENDER_EXTERNAL_HOSTNAME"):
            env.pop(key, None)
        env.update(settings)
        return subprocess.run(
            [sys.executable, "-c", f"from {module} import *; {expression}"],
            env=env, capture_output=True, text=True,
        )

    def test_local_sqlite(self):
        result = self.run_settings(
            "config.settings.development",
            "assert DATABASES['default']['ENGINE'] == 'django.db.backends.sqlite3'",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_legacy_postgres_config(self):
        result = self.run_settings(
            "config.settings.base",
            "assert DATABASES['default']['NAME'] == 'thermopor'; "
            "assert DATABASES['default']['HOST'] == 'localhost'",
            DB_ENGINE="postgresql", DB_NAME="thermopor",
            DB_USER="localuser", DB_PASSWORD="example-not-secret",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_render_neon_config(self):
        result = self.run_settings(
            "config.settings.production",
            "assert DATABASES['default']['NAME'] == 'neondb'; "
            "assert DATABASES['default']['OPTIONS']['sslmode'] == 'require'; "
            "assert DATABASES['default']['OPTIONS']['channel_binding'] == 'require'; "
            "assert 'thermopor-test.onrender.com' in ALLOWED_HOSTS; "
            "assert SECURE_PROXY_SSL_HEADER == ('HTTP_X_FORWARDED_PROTO', 'https'); "
            "assert 'whitenoise.middleware.WhiteNoiseMiddleware' in MIDDLEWARE; "
            "assert SESSION_COOKIE_SECURE and CSRF_COOKIE_SECURE and not DEBUG",
            DB_ENGINE="postgresql",
            DATABASE_URL="postgresql://testuser:example@db.example.org/neondb?sslmode=require&channel_binding=require",
            DJANGO_SECRET_KEY="test-only-" * 8,
            RENDER_EXTERNAL_HOSTNAME="thermopor-test.onrender.com",
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_reject_insecure_database_url(self):
        result = self.run_settings(
            "config.settings.base", "pass",
            DB_ENGINE="postgresql",
            DATABASE_URL="postgresql://testuser:example@db.example.org/neondb?sslmode=disable",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("DATABASE_URL debe exigir TLS", result.stderr)
