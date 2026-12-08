# InvoMind Backend — Agentic AI-Based Intelligent Invoice Processing System

A clean, modular, production-oriented **Python / FastAPI** backend built for learning, academic demonstrations, and real-world B2B invoice automation (5,000+ invoices/month).

## Key Features Implemented (Phases 1–15)
- **FastAPI Foundation**: `pydantic-settings`, structured `text`/`json` logging with `X-Request-ID` correlation, global standardized error responses, CORS, and OpenAPI/Swagger (`/docs`).
- **Database & Migrations**: SQLAlchemy 2.0 ORM with 21 relational tables (`organizations`, `roles`, `permissions`, `role_permissions`, `users`, `vendors`, `invoices`, `invoice_items`, `invoice_documents`, `extracted_invoice_data`, `validation_results`, `duplicate_records`, `anomaly_results`, `agent_executions`, `approval_workflows`, `approval_history`, `erp_integrations`, `erp_sync_logs`, `notifications`, `audit_logs`, `background_jobs`) and Alembic migrations supporting **SQLite** and **PostgreSQL**.
- **Auth & RBAC**: Argon2id password hashing, JWT access tokens + rotating refresh tokens, logout revocation, password change & reset workflows (with optional SMTP email delivery), 6 RBAC roles, 13 granular permissions, and strict multi-tenant organization isolation.
- **Upload, Storage, Vendors & Email Intake**: Single & bulk upload (`PDF`, `JPG`, `JPEG`, `PNG`, `TIFF`), magic-byte signature validation, filename sanitization, SHA-256 hashing, failed upload tracking, vendor master CRUD & verification (`/api/v1/vendors`), manual invoice correction (`PATCH /api/v1/invoices/{id}`), and provider-independent IMAP email intake.
- **OCR & Structured Extraction**: PyMuPDF selectable-text detection, OpenCV grayscale/upscale/Otsu preprocessing, Tesseract OCR integration, confidence scoring, and missing-field detection.
- **Validation & Duplicate Detection**: Arithmetic, GST (CGST/SGST vs IGST), GSTIN format, date rules, negative value checks, vendor/PO cross-checks, historical amount spikes, SHA-256 duplicate matching, metadata similarity scoring, and duplicate flag resolution (`/duplicate/resolve`).
- **Agentic AI & Anomaly Detection**: 8 specialized agents orchestrated via LangGraph/state-graph with local Ollama + optional Hugging Face Inference support, retries, execution history logging, rule-based fallbacks, and explainable anomaly risk scoring.
- **Approval Workflow, ERP & Background Jobs**: Pending queues, approve/reject/corrections/assign guards, in-app notifications, pluggable ERP adapters (`MockERPAdapter` + webhook), persistent DB-backed Celery + Redis background jobs, analytics, audit logs, and Redis/memory rate limiting.

## Quick Start (Windows PowerShell)

```powershell
cd backend

# 1. Install dependencies
$env:DISABLE_SQLALCHEMY_CEXT='1'
.\.venv\Scripts\python.exe -m pip install -r requirements.txt --no-binary sqlalchemy

# 2. Configure environment
Copy-Item .env.example .env
# Edit .env and set a random JWT_SECRET_KEY

# 3. Run migrations & seed RBAC roles
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe scripts\seed_db.py

# 4. (Optional) Generate synthetic test invoices in backend/samples/
.\.venv\Scripts\python.exe scripts\generate_sample_invoices.py

# 5. Start the API server
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
```

- Interactive Swagger Docs: http://127.0.0.1:8000/docs
- Architecture Guide: [docs/architecture.md](docs/architecture.md)
- Deployment Guide: [docs/deployment.md](docs/deployment.md)

## Running Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest
```
