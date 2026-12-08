"""
Deterministic parser that converts raw PDF/OCR invoice text into structured JSON,
computes per-field confidence scores, and identifies missing fields.

Why this file exists:
- Never assume OCR text is perfect or always structured identically.
- This parser extracts all standard invoice fields (vendor/buyer details, GSTINs,
  dates, PO number, CGST/SGST/IGST, line items, totals, payment terms) and acts
  both as Phase 5's baseline extractor and Phase 8's rule-based fallback when
  Ollama/LLM services are offline.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re

from app.schemas.extraction import ExtractedInvoicePayload, ExtractedLineItemSchema

# Official Indian 15-character GSTIN format
GSTIN_PATTERN = re.compile(r"\b(\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b")

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%d-%m-%Y",
    "%d.%m.%Y",
    "%d %b %Y",
    "%d %B %Y",
    "%b %d, %Y",
    "%B %d, %Y",
    "%Y/%m/%d",
)

_CRITICAL_FIELDS = (
    "invoice_number",
    "invoice_date",
    "vendor_name",
    "total_amount",
)
_STANDARD_FIELDS = (
    "due_date",
    "vendor_gstin",
    "vendor_address",
    "buyer_name",
    "buyer_gstin",
    "purchase_order_number",
    "subtotal_amount",
    "total_tax_amount",
    "payment_terms",
    "items",
)


@dataclass(frozen=True)
class ParsedInvoiceResult:
    """Output returned by `parse_invoice_text`."""

    payload: ExtractedInvoicePayload
    field_confidences: dict[str, float]
    missing_fields: list[str]
    overall_confidence: float


def _to_decimal(raw: str | None) -> Decimal | None:
    if not raw:
        return None
    cleaned = raw.replace(",", "").replace("₹", "").replace("$", "").strip()
    cleaned = re.sub(r"[^\d.-]", "", cleaned)
    if not cleaned or cleaned in {"-", "."}:
        return None
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"))
    except InvalidOperation:
        return None


def _parse_date_string(raw: str | None) -> date | None:
    if not raw:
        return None
    candidate = " ".join(raw.strip().split())
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(candidate, fmt).date()
        except ValueError:
            continue
    return None


def _find_labeled_date(text: str, labels: tuple[str, ...]) -> date | None:
    label_group = "|".join(labels)
    pattern = re.compile(
        rf"(?:{label_group})\s*[:#\-]?\s*([0-9]{{1,4}}[\/\-.][0-9]{{1,2}}[\/\-.][0-9]{{2,4}}|[A-Za-z]{{3,9}}\s+\d{{1,2}},?\s+\d{{4}}|\d{{1,2}}\s+[A-Za-z]{{3,9}}\s+\d{{4}})",
        re.IGNORECASE,
    )
    match = pattern.search(text)
    if not match:
        return None
    return _parse_date_string(match.group(1))


def _find_labeled_amount(text: str, labels: tuple[str, ...]) -> Decimal | None:
    label_group = "|".join(labels)
    pattern = re.compile(
        rf"(?:{label_group})(?:\s*\([^)]*\))?\s*[:\-]?\s*(?:INR|USD|EUR|GBP|Rs\.?|₹|\$|€|£)?\s*([0-9][0-9,]*(?:\.[0-9]{{1,2}})?)",
        re.IGNORECASE,
    )
    matches = pattern.findall(text)
    if not matches:
        return None
    return _to_decimal(matches[-1])


def _find_labeled_text(text: str, labels: tuple[str, ...]) -> str | None:
    label_group = "|".join(labels)
    pattern = re.compile(
        rf"^(?:{label_group})\s*[:#\-]\s*(.+)$",
        re.IGNORECASE | re.MULTILINE,
    )
    match = pattern.search(text)
    if not match:
        return None
    value = match.group(1).strip()
    return value or None


def _detect_currency(text: str) -> str:
    upper = text.upper()
    if "USD" in upper or "$" in text:
        return "USD"
    if "EUR" in upper or "€" in text:
        return "EUR"
    if "GBP" in upper or "£" in text:
        return "GBP"
    return "INR"


def _extract_party_gstins(text: str) -> tuple[str | None, str | None]:
    vendor_gstin: str | None = None
    buyer_gstin: str | None = None

    vendor_match = re.search(
        r"(?:Vendor|Supplier|Seller|From).*?GSTIN\s*[:\-]?\s*([A-Z0-9]{15})",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if vendor_match and GSTIN_PATTERN.fullmatch(vendor_match.group(1).upper()):
        vendor_gstin = vendor_match.group(1).upper()

    buyer_match = re.search(
        r"(?:Buyer|Bill\s*To|Customer|Recipient).*?GSTIN\s*[:\-]?\s*([A-Z0-9]{15})",
        text,
        re.IGNORECASE | re.DOTALL,
    )
    if buyer_match and GSTIN_PATTERN.fullmatch(buyer_match.group(1).upper()):
        buyer_gstin = buyer_match.group(1).upper()

    all_gstins = [g.upper() for g in GSTIN_PATTERN.findall(text)]
    if vendor_gstin is None and all_gstins:
        vendor_gstin = all_gstins[0]
    if buyer_gstin is None and len(all_gstins) > 1:
        for candidate in all_gstins:
            if candidate != vendor_gstin:
                buyer_gstin = candidate
                break

    return vendor_gstin, buyer_gstin


def _extract_line_items(text: str) -> list[ExtractedLineItemSchema]:
    """
    Parse structured or semi-structured invoice line item rows.

    Supports formats like:
    - `1. Cloud Hosting | Qty: 2 | Unit Price: 500.00 | Tax: 18% | Total: 1180.00`
    - `1  Cloud Hosting   2   500.00   18%   1180.00`
    """
    items: list[ExtractedLineItemSchema] = []

    pipe_pattern = re.compile(
        r"^(?:\d+[.)]\s*)?(.+?)\s*\|\s*Qty\s*[:=]?\s*(\d+(?:\.\d+)?)\s*\|\s*"
        r"(?:Unit\s*Price|Rate|Price)\s*[:=]?\s*(?:INR|USD|Rs\.?|₹|\$)?\s*([0-9,]+(?:\.\d+)?)\s*"
        r"(?:\|\s*(?:Tax|GST)\s*[:=]?\s*(\d+(?:\.\d+)?)%?)?\s*"
        r"(?:\|\s*(?:Total|Amount)\s*[:=]?\s*(?:INR|USD|Rs\.?|₹|\$)?\s*([0-9,]+(?:\.\d+)?))?$",
        re.IGNORECASE | re.MULTILINE,
    )
    for idx, match in enumerate(pipe_pattern.finditer(text), start=1):
        desc = match.group(1).strip()
        qty = Decimal(match.group(2))
        unit_price = _to_decimal(match.group(3)) or Decimal("0.00")
        tax_pct = Decimal(match.group(4)) if match.group(4) else Decimal("0.00")
        explicit_total = _to_decimal(match.group(5))
        base = (qty * unit_price).quantize(Decimal("0.01"))
        tax_amt = (base * tax_pct / Decimal("100")).quantize(Decimal("0.01"))
        line_total = explicit_total if explicit_total is not None else (base + tax_amt)
        items.append(
            ExtractedLineItemSchema(
                line_number=idx,
                description=desc,
                quantity=qty,
                unit_price=unit_price,
                tax_percentage=tax_pct,
                line_total=line_total,
            )
        )

    if items:
        return items

    # Fallback: whitespace/columnar invoice rows (e.g. `1  Server Maintenance  2  1500.00  18%  3540.00`)
    table_pattern = re.compile(
        r"^(?:(\d+)[.)]?\s+)?([A-Za-z][A-Za-z0-9 ,/&\-]{2,80}?)\s{2,}"
        r"(\d+(?:\.\d+)?)\s{1,}"
        r"(?:Rs\.?|₹|\$)?([0-9,]+(?:\.\d{1,2})?)\s{1,}"
        r"(?:(\d+(?:\.\d+)?)%\s{1,})?"
        r"(?:Rs\.?|₹|\$)?([0-9,]+(?:\.\d{1,2})?)$",
        re.MULTILINE,
    )
    for idx, match in enumerate(table_pattern.finditer(text), start=1):
        desc = match.group(2).strip()
        if any(
            skip in desc.lower()
            for skip in ("subtotal", "sub total", "total tax", "grand total", "cgst", "sgst", "igst")
        ):
            continue
        qty = Decimal(match.group(3))
        unit_price = _to_decimal(match.group(4)) or Decimal("0.00")
        tax_pct = Decimal(match.group(5)) if match.group(5) else Decimal("0.00")
        line_total = _to_decimal(match.group(6)) or (qty * unit_price).quantize(Decimal("0.01"))
        items.append(
            ExtractedLineItemSchema(
                line_number=int(match.group(1)) if match.group(1) else idx,
                description=desc,
                quantity=qty,
                unit_price=unit_price,
                tax_percentage=tax_pct,
                line_total=line_total,
            )
        )

    return items


def parse_invoice_text(
    raw_text: str,
    *,
    base_source_confidence: float = 0.92,
) -> ParsedInvoiceResult:
    """
    Parse raw extracted text into `ExtractedInvoicePayload` with per-field confidence.
    """
    text = raw_text or ""

    inv_num_match = re.search(
        r"(?:Invoice\s*(?:No\.?|Number|#)|Inv\s*#)\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-\/]{1,50})",
        text,
        re.IGNORECASE,
    )
    invoice_number = inv_num_match.group(1).strip() if inv_num_match else None

    po_match = re.search(
        r"(?:Purchase\s*Order(?:\s*No\.?|\s*Number)?|PO\s*(?:No\.?|Number|#))\s*[:\-]?\s*([A-Z0-9][A-Z0-9\-\/]{1,50})",
        text,
        re.IGNORECASE,
    )
    po_number = po_match.group(1).strip() if po_match else None

    invoice_date = _find_labeled_date(text, ("Invoice Date", "Inv Date", "Date", "Dated"))
    due_date = _find_labeled_date(text, ("Due Date", "Payment Due Date", "Payment Due"))

    vendor_name = _find_labeled_text(
        text, ("Vendor Name", "Vendor", "Supplier Name", "Supplier", "Seller", "From")
    )
    vendor_address = _find_labeled_text(text, ("Vendor Address", "Supplier Address"))
    buyer_name = _find_labeled_text(
        text, ("Buyer Name", "Buyer", "Bill To", "Customer Name", "Customer")
    )
    buyer_address = _find_labeled_text(text, ("Buyer Address", "Billing Address"))

    vendor_gstin, buyer_gstin = _extract_party_gstins(text)
    currency = _detect_currency(text)

    subtotal = _find_labeled_amount(text, ("Subtotal", "Sub Total", "Sub-Total", "Taxable Amount"))
    cgst = _find_labeled_amount(text, ("CGST",)) or Decimal("0.00")
    sgst = _find_labeled_amount(text, ("SGST",)) or Decimal("0.00")
    igst = _find_labeled_amount(text, ("IGST",)) or Decimal("0.00")

    explicit_total_tax = _find_labeled_amount(text, ("Total Tax", "Tax Total", "GST Total"))
    if explicit_total_tax is not None:
        total_tax: Decimal | None = explicit_total_tax
    elif cgst > 0 or sgst > 0 or igst > 0:
        total_tax = (cgst + sgst + igst).quantize(Decimal("0.01"))
    else:
        total_tax = None

    total_amount = _find_labeled_amount(
        text,
        ("Grand Total", "Final Invoice Amount", "Final Amount", "Total Amount", "Amount Payable", "Total"),
    )
    payment_terms = _find_labeled_text(text, ("Payment Terms", "Terms"))
    if payment_terms is None:
        terms_match = re.search(r"\b(Net\s+\d+\s+Days|Due\s+on\s+Receipt)\b", text, re.IGNORECASE)
        if terms_match:
            payment_terms = terms_match.group(1)

    items = _extract_line_items(text)

    payload = ExtractedInvoicePayload(
        invoice_number=invoice_number,
        invoice_date=invoice_date,
        due_date=due_date,
        vendor_name=vendor_name,
        vendor_address=vendor_address,
        vendor_gstin=vendor_gstin,
        buyer_name=buyer_name,
        buyer_address=buyer_address,
        buyer_gstin=buyer_gstin,
        purchase_order_number=po_number,
        currency=currency,
        items=items,
        subtotal_amount=subtotal,
        cgst_amount=cgst,
        sgst_amount=sgst,
        igst_amount=igst,
        total_tax_amount=total_tax,
        total_amount=total_amount,
        payment_terms=payment_terms,
    )

    # Calculate per-field confidence scores & list missing fields honestly
    base = max(0.0, min(0.99, base_source_confidence))
    field_confidences: dict[str, float] = {}
    missing_fields: list[str] = []

    all_tracked = _CRITICAL_FIELDS + _STANDARD_FIELDS
    for field_name in all_tracked:
        val = getattr(payload, field_name)
        is_present = bool(val) if field_name == "items" else (val is not None and val != "")
        if is_present:
            field_confidences[field_name] = round(base, 3)
        else:
            field_confidences[field_name] = 0.0
            missing_fields.append(field_name)

    # Overall confidence weights critical fields more heavily than optional fields
    if not text.strip():
        overall = 0.0
    else:
        crit_present = sum(1 for f in _CRITICAL_FIELDS if f not in missing_fields)
        std_present = sum(1 for f in _STANDARD_FIELDS if f not in missing_fields)
        completeness = (0.7 * (crit_present / len(_CRITICAL_FIELDS))) + (
            0.3 * (std_present / len(_STANDARD_FIELDS))
        )
        overall = round(min(0.99, base * completeness), 3)

    return ParsedInvoiceResult(
        payload=payload,
        field_confidences=field_confidences,
        missing_fields=missing_fields,
        overall_confidence=overall,
    )
