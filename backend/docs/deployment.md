# InvoMind Deployment Guide (Local, Docker & Cloud)

## 1. Local Docker-Free Execution (Beginner Mode - SQLite)
Ideal for college laptops with zero database/Redis setup:

```powershell
cd backend
$env:DISABLE_SQLALCHEMY_CEXT='1'
.\.venv\Scripts\python.exe -m pip install -r requirements.txt --no-binary sqlalchemy
Copy-Item .env.example .env
# Generate a strong JWT secret and paste into .env:
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe scripts\seed_db.py
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

## 2. Local Docker-Free Execution with PostgreSQL, Redis, Tesseract & Ollama
1. **PostgreSQL 18**: Start the Windows `postgresql-x64-18` service, create database `invmind_db` and user `invmind_user`, and set `DATABASE_URL=postgresql+pg8000://invmind_user:<password>@localhost:5432/invmind_db` in `.env`.
2. **Tesseract OCR (Optional for scanned images/PDFs)**: Install Tesseract OCR for Windows and set `TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe` if not in `PATH`.
3. **Redis & Celery Worker (Optional for true async worker queue)**:
   - Install Memurai (Redis-compatible for Windows) or run Redis in WSL2.
   - Set `REDIS_URL=redis://127.0.0.1:6379/0`, `CELERY_BROKER_URL=redis://127.0.0.1:6379/0`, `CELERY_RESULT_BACKEND=redis://127.0.0.1:6379/1`.
   - Start Celery worker in a second terminal:
     ```powershell
     .\.venv\Scripts\python.exe -m celery -A app.workers.celery_app:celery_app worker --loglevel=info --pool=solo
     ```
4. **Ollama Local LLM (Optional)**: Install Ollama, pull a small model (`ollama pull llama3.2`), and run `ollama serve`. When offline, InvoMind automatically uses rule-based fallbacks.

## 3. Containerized Execution (Docker Compose)
```bash
cd backend
cp .env.example .env
# Set JWT_SECRET_KEY and POSTGRES_PASSWORD in .env
docker compose up --build
```
This launches PostgreSQL 16, Redis 7, the FastAPI API on port `8000`, and a Celery worker container.

## 4. Cloud Deployment & Free-Tier Limits Warning
> [!WARNING]
> **Cloud providers frequently change free-tier limits, sleep policies, and pricing. Never assume any cloud host is permanently free or unlimited.**

Typical student-friendly options and their real limitations:
- **Render (Web Service + Background Worker)**:
  - Free Web Services spin down after 15 minutes of inactivity (causing ~30–60s cold starts) and have ephemeral local disks (meaning local `uploads/` files vanish on redeploy unless you attach object storage like S3/R2!).
  - Background Celery workers and persistent disks typically require paid tiers (~\$7+/month per service).
- **Neon / Supabase (Managed PostgreSQL)**:
  - Free tiers enforce strict storage caps (e.g., ~0.5 GB), compute-hour quotas, and auto-suspend after idle periods. Exceeding storage or active compute limits triggers throttling or paid usage charges.
- **Upstash (Managed Redis)**:
  - Free tiers cap daily/monthly commands and memory size; high-frequency Celery polling (`celery` heartbeat/result checks) can exhaust free command quotas quickly unless tuned or switched to a dedicated VPS/Docker host.
- **Object Storage Note for Production**:
  - For real commercial deployments with multiple servers or ephemeral cloud containers, implement an S3/R2/Azure Blob subclass of `StorageBackend` in `app/services/storage_service.py` so uploaded PDFs/images survive container restarts.
