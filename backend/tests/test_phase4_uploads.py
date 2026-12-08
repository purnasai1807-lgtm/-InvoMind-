"""
Phase 4 Automated Tests:
Single & bulk invoice upload, magic-byte & size validation, path traversal safety,
local file storage & download, upload history & failed upload tracking,
email intake provider abstraction, deletion, and organization isolation.
"""

import io
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import Session

from app.api.dependencies import RequestContextMeta
from app.core.config import Settings
from app.db.models.invoice import Invoice
from app.integrations.email_intake import (
    EmailIntakeProvider,
    IncomingEmailAttachment,
    IncomingEmailMessage,
)
from app.repositories.user_repository import UserRepository
from app.services.invoice_upload_service import InvoiceUploadService


def _minimal_pdf_bytes(text_hint: str = "INV-1001") -> bytes:
    """Create a valid minimal single-page PDF byte stream."""
    return (
        f"%PDF-1.4\n1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
        f"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n"
        f"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 300 144] >> endobj\n"
        f"% {text_hint}\n%%EOF\n"
    ).encode("ascii")


def _image_bytes(fmt: str) -> bytes:
    """Generate real valid PNG, JPEG, or TIFF bytes using Pillow."""
    buf = io.BytesIO()
    img = Image.new("RGB", (120, 60), color=(255, 255, 255))
    img.save(buf, format=fmt)
    return buf.getvalue()


def _register_and_get_headers(
    client: TestClient, *, email: str, org_name: str
) -> tuple[dict[str, str], int]:
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "full_name": "Finance User",
            "password": "StrongPassword1",
            "organization_name": org_name,
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return (
        {"Authorization": f"Bearer {data['tokens']['access_token']}"},
        data["user"]["organization_id"],
    )


def test_single_upload_formats_download_and_delete(
    client: TestClient, test_settings: Settings, db_session: Session
) -> None:
    """Upload PDF, PNG, JPEG, and TIFF invoices, download bytes, and delete safely."""
    headers, org_id = _register_and_get_headers(
        client, email="uploads@alpha.example", org_name="Alpha Uploads Ltd"
    )

    samples = [
        ("invoice_1.pdf", _minimal_pdf_bytes(), "application/pdf"),
        ("invoice_2.png", _image_bytes("PNG"), "image/png"),
        ("invoice_3.jpg", _image_bytes("JPEG"), "image/jpeg"),
        ("invoice_4.tiff", _image_bytes("TIFF"), "image/tiff"),
    ]

    uploaded_ids: list[int] = []
    for filename, payload_bytes, mime in samples:
        resp = client.post(
            "/api/v1/invoices/upload",
            headers=headers,
            files={"file": (filename, payload_bytes, mime)},
            data={"invoice_number": f"NUM-{filename}", "vendor_name": "Apex Logistics"},
        )
        assert resp.status_code == 201, resp.text
        body = resp.json()
        assert body["invoice"]["status"] == "uploaded"
        assert body["document"]["mime_type"] == mime
        assert len(body["document"]["file_sha256"]) == 64
        uploaded_ids.append(body["invoice"]["id"])

        # Download back stored document and confirm exact byte match
        dl = client.get(
            f"/api/v1/invoices/{body['invoice']['id']}/documents/{body['document']['id']}/download",
            headers=headers,
        )
        assert dl.status_code == 200
        assert dl.content == payload_bytes

    # List & filter pagination
    list_resp = client.get(
        "/api/v1/invoices?page=1&page_size=2&search=NUM-invoice_1", headers=headers
    )
    assert list_resp.status_code == 200
    assert list_resp.json()["total"] == 1

    # Detail endpoint includes documents
    detail_resp = client.get(f"/api/v1/invoices/{uploaded_ids[0]}", headers=headers)
    assert detail_resp.status_code == 200
    assert len(detail_resp.json()["documents"]) == 1

    # Delete invoice removes DB row and stored file on disk
    stored_rel = detail_resp.json()["documents"][0]["stored_filename"]
    del_resp = client.delete(f"/api/v1/invoices/{uploaded_ids[0]}", headers=headers)
    assert del_resp.status_code == 200
    assert (
        client.get(f"/api/v1/invoices/{uploaded_ids[0]}", headers=headers).status_code
        == 404
    )
    org_files = list((test_settings.upload_path / f"org_{org_id}").rglob(stored_rel))
    assert org_files == []

    # Approved invoices cannot be deleted
    inv2 = db_session.get(Invoice, uploaded_ids[1])
    assert inv2 is not None
    inv2.status = "approved"
    db_session.commit()
    assert (
        client.delete(f"/api/v1/invoices/{uploaded_ids[1]}", headers=headers).status_code
        == 400
    )


def test_file_validation_security_and_failed_history(
    client: TestClient, test_settings: Settings
) -> None:
    """Reject spoofed extensions, bad magic bytes, empty files, oversized files, and log failures."""
    headers, org_id = _register_and_get_headers(
        client, email="sec@alpha.example", org_name="Secure Uploads Corp"
    )

    # 1. Spoofed EXE renamed to .pdf
    spoof_resp = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("../../evil.pdf", b"MZ\x90\x00not_a_pdf", "application/pdf")},
    )
    assert spoof_resp.status_code == 400
    assert "signature does not match" in spoof_resp.json()["error"]["message"]

    # 2. Unsupported file extension
    ext_resp = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("script.sh", b"#!/bin/bash\necho hi", "text/plain")},
    )
    assert ext_resp.status_code == 400

    # 3. Empty file
    empty_resp = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert empty_resp.status_code == 400

    # 4. Path traversal filename with valid PDF bytes must stay inside org upload folder
    safe_resp = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("../../outside_attempt.pdf", _minimal_pdf_bytes(), "application/pdf")},
    )
    assert safe_resp.status_code == 201
    stored_name = safe_resp.json()["document"]["stored_filename"]
    assert "/" not in stored_name and "\\" not in stored_name
    assert list((test_settings.upload_path / f"org_{org_id}").rglob(stored_name))

    # 5. Upload history tracks both stored and failed attempts
    hist_resp = client.get("/api/v1/invoices/uploads/history", headers=headers)
    assert hist_resp.status_code == 200
    events = hist_resp.json()["items"]
    assert any(item["event_type"] == "stored" for item in events)
    assert any(item["event_type"] == "failed" for item in events)

    # 6. Oversized upload rejected
    test_settings.MAX_UPLOAD_SIZE_MB = 1
    big_pdf = b"%PDF-1.4\n" + (b"0" * (1024 * 1024 + 50))
    big_resp = client.post(
        "/api/v1/invoices/upload",
        headers=headers,
        files={"file": ("huge.pdf", big_pdf, "application/pdf")},
    )
    assert big_resp.status_code == 400
    assert "exceeds maximum allowed size" in big_resp.json()["error"]["message"]


def test_bulk_upload_partial_success_and_org_isolation(client: TestClient) -> None:
    """Bulk upload stores valid invoices, tracks invalid ones, and isolates tenants."""
    headers_a, _ = _register_and_get_headers(
        client, email="a@tenanta.example", org_name="Tenant A"
    )
    headers_b, _ = _register_and_get_headers(
        client, email="b@tenantb.example", org_name="Tenant B"
    )

    bulk_resp = client.post(
        "/api/v1/invoices/bulk-upload",
        headers=headers_a,
        files=[
            ("files", ("inv_a.pdf", _minimal_pdf_bytes("A"), "application/pdf")),
            ("files", ("inv_b.png", _image_bytes("PNG"), "image/png")),
            ("files", ("bad.txt", b"not allowed", "text/plain")),
        ],
    )
    assert bulk_resp.status_code == 201, bulk_resp.text
    bulk_data = bulk_resp.json()
    assert bulk_data["total_files"] == 3
    assert bulk_data["uploaded_count"] == 2
    assert bulk_data["failed_count"] == 1
    assert bulk_data["failed"][0]["filename"] == "bad.txt"

    inv_id = bulk_data["uploaded"][0]["invoice"]["id"]
    doc_id = bulk_data["uploaded"][0]["document"]["id"]

    # Tenant B must NOT see, download, or delete Tenant A's invoice
    assert client.get(f"/api/v1/invoices/{inv_id}", headers=headers_b).status_code == 404
    assert (
        client.get(
            f"/api/v1/invoices/{inv_id}/documents/{doc_id}/download", headers=headers_b
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/invoices/{inv_id}", headers=headers_b).status_code == 404


class _StubEmailProvider(EmailIntakeProvider):
    """In-memory email provider used to test provider-independent ingestion."""

    def fetch_unread_messages(self, *, limit: int = 25) -> list[IncomingEmailMessage]:
        return [
            IncomingEmailMessage(
                message_id="<msg-101@vendor.example>",
                sender="billing@vendor.example",
                subject="Invoice #101",
                attachments=[
                    IncomingEmailAttachment(
                        filename="email_inv.pdf",
                        content_type="application/pdf",
                        content=_minimal_pdf_bytes("EMAIL-101"),
                    ),
                    IncomingEmailAttachment(
                        filename="virus.exe",
                        content_type="application/octet-stream",
                        content=b"MZ\x90\x00bad",
                    ),
                ],
            )
        ]


def test_email_intake_honest_unconfigured_and_provider_ingestion(
    client: TestClient, db_session: Session, test_settings: Settings
) -> None:
    """Unconfigured IMAP fails honestly; injecting a provider ingests valid attachments."""
    headers, _ = _register_and_get_headers(
        client, email="intake@alpha.example", org_name="Email Intake Org"
    )

    # Unconfigured IMAP must return clear 400 error instead of faking success
    unconf_resp = client.post("/api/v1/invoices/intake/email-sync", headers=headers)
    assert unconf_resp.status_code == 400
    assert "not configured" in unconf_resp.json()["error"]["message"].lower()

    user = UserRepository(db_session).get_by_email("intake@alpha.example")
    assert user is not None

    summary = InvoiceUploadService(db_session, test_settings).ingest_from_email(
        user,
        meta=RequestContextMeta(ip_address="127.0.0.1", user_agent="pytest", request_id="em1"),
        provider=_StubEmailProvider(),
    )
    assert summary.messages_scanned == 1
    assert summary.invoices_ingested == 1
    assert summary.attachments_failed == 1

    ingested = db_session.get(Invoice, summary.ingested_invoice_ids[0])
    assert ingested is not None
    assert ingested.source_channel == "email_intake"
    assert ingested.documents[0].email_sender == "billing@vendor.example"
