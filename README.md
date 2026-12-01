# THERMOPOR ERP 2026
Monolito Django 5.2 para operación industrial. Versión de desarrollo para pruebas locales; no certificada para producción.

## Windows (PowerShell)
Requisitos: Python 3.12 (con py launcher). Node.js LTS opcional para Chart.js, Tailwind, HTMX e iconos.
```powershell
powershell -ExecutionPolicy Bypass -File .\setup.ps1
.\.venv\Scripts\python.exe manage.py createsuperuser
# Opcional: sustituya admin por su usuario; crea datos exclusivamente sintéticos:
.\.venv\Scripts\python.exe manage.py seed_demo --username admin --with-orders
powershell -ExecutionPolicy Bypass -File .\run.ps1
```
Abra http://127.0.0.1:8000. No hay credenciales por defecto. Para una base vacía real, no ejecute seed_demo; cree los catálogos desde la interfaz.

## Linux / macOS
```bash
bash setup.sh
.venv/bin/python manage.py createsuperuser
.venv/bin/python manage.py runserver
```

## Verificación
```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test --settings=config.settings.testing
python manage.py reconcile_inventory
```
SQLite para desarrollo. PostgreSQL para concurrencia real: exportar DB_ENGINE=postgresql y DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT; ver .env.example. No se carga .env automáticamente.
La configuración de producción requiere secreto fuerte, hosts explícitos, HTTPS y PostgreSQL. No es una guía de despliegue productivo completa.

## Alcance
Catálogos, formulario único de pedidos, estados y auditoría, inventario/producción, transporte, facturas externas, remisión, cartera SIIGO y reportes/analytics. Los archivos originales empresariales no se suben a este repositorio público.
Ver DECISIONS.md, IMPLEMENTATION_STATUS.md y docs/ para restricciones, trazabilidad y reglas pendientes.
