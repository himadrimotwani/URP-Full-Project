#!/bin/bash
set -euo pipefail

echo "Pulling latest code..."
git pull origin main

echo "Installing dependencies..."
pip install -r requirements.txt

echo "Running database migrations..."
# In production the schema is managed by Alembic (set AUTO_CREATE_TABLES=false
# in .env). This applies any new migrations.
alembic upgrade head

echo "Seeding config (idempotent)..."
python -m scripts.seed || true

echo "Restarting backend..."
# NOTE: prefer the systemd service (see DEPLOYMENT.md). This nohup fallback is
# kept for compatibility with the original single-process deploy.
pkill -f uvicorn || true
nohup python3.11 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 > app.log 2>&1 &

echo "Deployment complete"
