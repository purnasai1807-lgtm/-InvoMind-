# InvoMind Backend Architecture Guide

## Overview
InvoMind is a multi-tenant, modular FastAPI backend built for processing 5,000+ invoices per month safely and transparently.

```text
Client / Swagger / Email Intake
       │
       ▼
API Layer (app/api/v1/endpoints/) ── Auth, RBAC, Rate Limiting, Validation
       │
       ▼
Service Layer (app/services/) ────── Business Logic & Audit Logging
       │
       ├──▶ Repository & DB Layer (app/repositories/, app/db/) ── 21 PostgreSQL/SQLite Tables
       ├──▶ Document & OCR Layer (app/processors/) ────────────── PyMuPDF, OpenCV, Tesseract
       ├──▶ Agentic AI Workflow (app/agents/, app/workflows/) ─── 8 Specialized Agents + Fallback
       ├──▶ Integrations (app/integrations/) ──────────────────── IMAP Email & Pluggable ERP Adapters
       └──▶ Background Workers (app/workers/) ─────────────────── Celery + Redis (with Eager Fallback)
```

## The 8 Specialized Agents
1. **InvoiceClassificationAgent**: Categorizes invoice type (`tax_invoice`, `credit_note`, etc.) & expense category (`cloud_infrastructure`, `software_saas`, etc.).
2. **DataExtractionAgent**: Extracts structured invoice JSON, field confidences, and missing fields (Ollama + deterministic parser fallback).
3. **ValidationAgent**: Enforces arithmetic, GST split (CGST/SGST vs IGST), GSTIN format, date rules, PO/vendor checks, and unusual amount spikes.
4. **DuplicateDetectionAgent**: Compares SHA-256 file hashes + normalized invoice number, vendor, amount, and date similarity.
5. **FraudAndAnomalyAgent**: Computes statistical 3-sigma outliers, unverified vendor spikes, weekend patterns, and potential split-billing indicators without auto-accusing vendors.
6. **ApprovalRoutingAgent**: Assigns invoices to `finance_manager` or `invoice_reviewer`; strictly forbids auto-approval on failed, duplicate, risky, or low-confidence invoices.
7. **ERPIntegrationAgent**: Guards ERP exports so only human-approved invoices sync to configured ERP adapters.
8. **ReportingAgent**: Aggregates live invoice, validation failure, and processing counts directly from SQL.

## Role-Based Access Control (6 Roles)
- `super_admin`: Platform-wide cross-organization administration.
- `organization_admin`: Manages users, ERP integrations, approvals, and invoices within their organization.
- `finance_manager`: Approves/rejects high-risk invoices, triggers ERP exports, views analytics & audit logs.
- `accountant`: Uploads, processes, validates invoices, exports approved invoices, views analytics.
- `invoice_reviewer`: Reviews pending queues, approves/rejects/requests corrections.
- `employee`: Uploads and tracks their organization's invoices.
