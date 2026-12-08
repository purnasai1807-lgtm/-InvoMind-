"""
Generate synthetic sample invoice files (PDF and PNG) inside `backend/samples/`
for student testing and demonstrations. All files are clearly marked SYNTHETIC.

Run from `backend/`:
    .\\.venv\\Scripts\\python.exe scripts\\generate_sample_invoices.py
"""

from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw

BACKEND_DIR = Path(__file__).resolve().parents[1]
SAMPLES_DIR = BACKEND_DIR / "samples"


def _create_pdf(path: Path, lines: list[str]) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 48
    for line in lines:
        page.insert_text((45, y), line, fontsize=11)
        y += 19
    doc.save(str(path))
    doc.close()


def _create_png(path: Path, lines: list[str]) -> None:
    img = Image.new("RGB", (900, 620), color=(255, 255, 255))
    draw = ImageDraw.Draw(img)
    y = 32
    for line in lines:
        draw.text((30, y), line, fill=(20, 20, 20))
        y += 28
    img.save(str(path), format="PNG")


def generate_all() -> list[Path]:
    SAMPLES_DIR.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []

    valid_pdf = SAMPLES_DIR / "sample_valid_invoice.pdf"
    _create_pdf(
        valid_pdf,
        [
            "SYNTHETIC EXAMPLE - FOR EDUCATIONAL TESTING ONLY",
            "TAX INVOICE",
            "Invoice No: INV-SYNTH-2026-001",
            "Invoice Date: 2026-12-01",
            "Due Date: 2026-12-31",
            "PO Number: PO-SYNTH-101",
            "Vendor Name: Synthetic Cloud Technologies Pvt Ltd",
            "Vendor Address: 100 Tech Park, Bengaluru 560001",
            "Vendor GSTIN: 29AABCS1429B1Z5",
            "Buyer Name: Synthetic Student Enterprise Ltd",
            "Buyer Address: 25 Campus Lane, Pune 411001",
            "Buyer GSTIN: 27AAACS9876C1Z2",
            "Payment Terms: Net 30 Days",
            "1. Cloud Compute Cluster | Qty: 2 | Unit Price: 4000.00 | Tax: 18% | Total: 9440.00",
            "2. Managed Postgres Database | Qty: 1 | Unit Price: 2000.00 | Tax: 18% | Total: 2360.00",
            "Subtotal: INR 10000.00",
            "CGST: INR 900.00",
            "SGST: INR 900.00",
            "IGST: INR 0.00",
            "Total Tax: INR 1800.00",
            "Grand Total: INR 11800.00",
        ],
    )
    created.append(valid_pdf)

    invalid_pdf = SAMPLES_DIR / "sample_invalid_math_invoice.pdf"
    _create_pdf(
        invalid_pdf,
        [
            "SYNTHETIC EXAMPLE - INTENTIONAL VALIDATION ERRORS FOR TESTING",
            "TAX INVOICE",
            "Invoice No: INV-SYNTH-BAD-999",
            "Invoice Date: 2026-12-10",
            "Due Date: 2026-12-01",
            "Vendor Name: Synthetic BadMath Vendors",
            "Vendor GSTIN: INVALIDGSTIN99",
            "Subtotal: INR 5000.00",
            "CGST: INR 450.00",
            "SGST: INR 450.00",
            "Total Tax: INR 900.00",
            "Grand Total: INR 9999.00",
        ],
    )
    created.append(invalid_pdf)

    scanned_png = SAMPLES_DIR / "sample_scanned_invoice.png"
    _create_png(
        scanned_png,
        [
            "SYNTHETIC EXAMPLE - SCANNED IMAGE SAMPLE",
            "Invoice No: INV-SCAN-2026-007",
            "Invoice Date: 2026-12-03",
            "Vendor Name: Synthetic Print & Logistics",
            "Vendor GSTIN: 27AABCP1111D1Z8",
            "Subtotal: INR 1000.00",
            "CGST: INR 90.00",
            "SGST: INR 90.00",
            "Total Tax: INR 180.00",
            "Grand Total: INR 1180.00",
        ],
    )
    created.append(scanned_png)
    return created


if __name__ == "__main__":
    paths = generate_all()
    for p in paths:
        print(f"Generated synthetic sample: {p}")
