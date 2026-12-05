# Deployment Guide

**Written for:** whoever operates the AWS infrastructure for this project (a developer or TA setting up the VM and deploying updates).

This describes how to run the URP backend with PostgreSQL on the AWS EC2 VM, and how the static frontend is served. It complements the local-dev instructions in [README.md](README.md).

---

## Architecture

| Component | Where | Notes |
|---|---|---|
| Backend (FastAPI + Uvicorn) | EC2 Linux VM, port 8000 | Python 3.11 |
| Database (PostgreSQL 16) | EC2 (local) **or** AWS RDS | RDS recommended for durability + backups |
| Frontend (static files) | S3 bucket + CloudFront | `frontend/` synced on deploy |
| API routing | CloudFront behavior `/api/*` → EC2 | Frontend calls same-origin `/api` in production |

The backend registers every route twice — bare and under `/api` — so CloudFront can forward `/api/*` to the VM while serving the SPA from the bucket root.

---

## 1. Provision PostgreSQL

**Option A — AWS RDS (recommended).** Create a PostgreSQL 16 instance, note the host/port/user/password/db, and ensure the EC2 security group can reach it on 5432.

**Option B — Postgres on the EC2 VM.**
```bash
sudo apt-get update && sudo apt-get install -y postgresql
sudo -u postgres psql -c "CREATE USER urp WITH PASSWORD 'CHANGE_ME';"
sudo -u postgres psql -c "CREATE DATABASE urp OWNER urp;"
```

Either way, set the connection string in the backend `.env`:
```
DATABASE_URL=postgresql+psycopg://urp:CHANGE_ME@<host>:5432/urp
```

> **This is the step that makes data durable.** Until a persistent Postgres (RDS or an on-VM instance with a managed data directory) is in place, any data is disposable. The local docker-compose Postgres is for development only.

---

## 2. Backend environment (`backend/.env`)

Copy `backend/.env.example` and set at least:

```
DATABASE_URL=postgresql+psycopg://urp:...@<host>:5432/urp
AUTO_CREATE_TABLES=false            # production: manage schema with Alembic
JWT_SECRET=<48+ random chars>       # python -c "import secrets;print(secrets.token_urlsafe(48))"
INSTRUCTOR_ACCESS_CODE=<shared code>
INSTRUCTOR_EMAILS=prof@example.edu  # optional: auto-grant instructor role
OPENROUTER_API_KEY=...              # or OPENAI_API_KEY
LOG_LEVEL=INFO
LOG_JSON=true
```

Never commit `.env` (it is gitignored).

---

## 3. First-time schema + seed

From `backend/` on the VM, with the venv active and `.env` in place:

```bash
pip install -r requirements.txt
alembic upgrade head          # create all tables
python -m scripts.seed        # seed economic/negotiation config from JSON/CSV
```

To carry over legacy JSONL records from the old file-based storage (if any exist under `backend/storage/`):

```bash
python -m scripts.import_jsonl
```

On every later deploy, `alembic upgrade head` applies any new migrations. When you change the models, generate a migration first (on a machine with DB access):

```bash
alembic revision --autogenerate -m "describe change"
```

---

## 4. Run the backend as a service (recommended)

The repo's `deploy.sh` keeps a `nohup uvicorn` fallback, but a **systemd** unit is more robust (auto-restart, logs via journald):

```ini
# /etc/systemd/system/urp.service
[Unit]
Description=URP FastAPI backend
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/URP-Full-Project/backend
EnvironmentFile=/home/ubuntu/URP-Full-Project/backend/.env
ExecStart=/home/ubuntu/URP-Full-Project/backend/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now urp
sudo systemctl status urp
journalctl -u urp -f          # live logs
```

For multiple workers, add `--workers N`. The game-state concurrency uses a per-session lock **plus** a `SELECT ... FOR UPDATE` row lock, so Postgres (not SQLite) is required when running more than one worker.

---

## 5. Deploy workflow

`backend/.github/workflows/deploy.yml` deploys the backend on push to `main` (SSH to the VM, `git pull`, `./deploy.sh`). `frontend/.github/workflows/deploy.yml` syncs `frontend/` to S3 and invalidates CloudFront.

GitHub Actions **secrets** used:

- Backend: `EC2_HOST`, `EC2_USER`, `EC2_SSH_KEY_B64` (base64 private key)
- Frontend: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `S3_BUCKET`, `CLOUDFRONT_DISTRIBUTION_ID`

`deploy.sh` runs `alembic upgrade head` and `python -m scripts.seed` before restarting, so schema changes ship with code. Ensure `.env` on the VM has `AUTO_CREATE_TABLES=false` in production.

---

## 6. CloudFront `/api` routing

Create a CloudFront behavior for path pattern `/api/*` whose origin is the EC2 VM (`http://<ec2-host>:8000`), forwarding the `Authorization` header (needed for the bearer token) and query strings. The default behavior serves the S3 bucket (the SPA). CORS on the backend is permissive (`allow_origins=["*"]`); tighten it to your domain for production if desired (`app/main.py`).

---

## 7. Backups & logs

- **Backups:** on RDS, enable automated snapshots. On an on-VM Postgres, schedule `pg_dump`:
  ```bash
  pg_dump "$DATABASE_URL" | gzip > /backups/urp-$(date +%F).sql.gz
  ```
- **Logs:** application logs go to stdout (journald under systemd) and to rotating files under `backend/logs/` (`LOG_DIR`). Student actions are also persisted in the `event_logs` table. Set `LOG_JSON=true` for machine-readable logs.

---

## 8. Health checks

- `GET /api/health` → `{"status":"ok"}`
- `GET /api/ai/status` → AI provider connectivity

Point your load balancer / uptime monitor at `/api/health`.
