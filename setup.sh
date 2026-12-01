#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
if command -v npm >/dev/null; then
  (npm install && npm run build) || echo "Advertencia: recursos frontend opcionales no compilados."
fi
.venv/bin/python manage.py migrate --noinput
.venv/bin/python manage.py check
.venv/bin/python manage.py seed_demo
echo "Cree un usuario: .venv/bin/python manage.py createsuperuser"
echo "Inicie: .venv/bin/python manage.py runserver"
