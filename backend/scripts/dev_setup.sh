#!/usr/bin/env bash
# One-shot local backend setup (SQLite unless DB_NAME is set in .env)
set -euo pipefail
cd "$(dirname "$0")/.."
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
python manage.py makemigrations chama
python manage.py migrate
python manage.py test chama
echo "Done. Start the API with: source .venv/bin/activate && python manage.py runserver"
