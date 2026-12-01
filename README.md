# THERMOPOR ERP 2026

Monolito Django, desarrollo inicial. No apto para producción todavía.

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Windows: activar con .venv\Scripts\activate. Python 3.12 recomendado. Variables de .env.example se exportan en el shell; Django no carga el archivo automáticamente. No subir datos reales, secretos ni documentos originales al repositorio público.
