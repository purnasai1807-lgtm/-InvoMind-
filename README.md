# InvoMind — Agentic AI Intelligent Invoice Processing System

Full-stack intelligent invoice ingestion, OCR/PDF extraction, multi-agent AI validation, duplicate & anomaly detection, RBAC approval workflows, ERP integration, and audit analytics.

## Repository Structure

- [`backend/`](backend/) — FastAPI + SQLAlchemy + Alembic + LangGraph-style 8-agent pipeline + PyMuPDF/OpenCV/Tesseract + Celery/Redis + Pytest suite (21 SQL tables, 64 REST routes).
- [`frontend/`](frontend/) — React 19 + TypeScript + Vite 6 + Tailwind CSS v4 web application connected directly to all FastAPI endpoints.

## Quick Start (Local Development)

### 1. Start the Backend (`http://127.0.0.1:8000`)

```powershell
cd backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- Swagger UI: `http://127.0.0.1:8000/docs`
- Detailed backend guide: [`backend/README.md`](backend/README.md)

### 2. Start the Frontend (`http://127.0.0.1:3000`)

In a second terminal:

```powershell
cd frontend
$env:ComSpec = "C:\Windows\System32\cmd.exe"
node .\node_modules\vite\bin\vite.js --port 3000 --host 127.0.0.1
```

Open `http://127.0.0.1:3000` in your browser. Vite proxies `/api/*` and `/health` directly to `http://127.0.0.1:8000`.

### 3. Sample Invoices for Testing

Generate or upload sample invoices from `backend/samples/`:
- `backend/samples/sample_valid_invoice.pdf`
- `backend/samples/sample_invalid_math_invoice.pdf`
- `backend/samples/sample_scanned_invoice.png`

## Verification Commands

- **Backend tests & schema check:**
  ```powershell
  cd backend
  .\.venv\Scripts\python.exe -m alembic check
  .\.venv\Scripts\python.exe -m pytest
  ```
- **Frontend typecheck & production build:**
  ```powershell
  cd frontend
  $env:ComSpec = "C:\Windows\System32\cmd.exe"
  node .\node_modules\typescript\bin\tsc -b
  node .\node_modules\vite\bin\vite.js build
  ```
