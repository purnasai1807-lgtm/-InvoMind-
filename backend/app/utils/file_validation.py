"""
Secure invoice file validation helpers (magic bytes, size, filename sanitization, SHA-256).

Why this file exists:
- A malicious user can rename `malware.exe` to `invoice.pdf` and spoof the
  HTTP `Content-Type` header.
- Checking the actual binary header ("magic bytes") of the uploaded file plus
  sanitizing filenames prevents path traversal and spoofed file uploads.
"""

import hashlib
import io
import re
from dataclasses import dataclass
from pathlib import Path

from app.core.exceptions import BadRequestException

EXTENSION_TO_MIME: dict[str, str] = {
    ".pdf": "application/pdf",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
}

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


@dataclass(frozen=True)
class ValidatedFileResult:
    """Validated file metadata computed before persisting to storage."""

    original_filename: str
    sanitized_filename: str
    extension: str
    detected_mime_type: str
    file_size_bytes: int
    file_sha256: str


def sanitize_filename(filename: str | None) -> str:
    """Strip directory components and unsafe characters from a user-supplied filename."""
    raw_name = Path(filename or "invoice").name
    cleaned = _SAFE_FILENAME_RE.sub("_", raw_name).strip("._")
    return cleaned[:180] or "invoice"


def matches_magic_bytes(content: bytes, extension: str) -> bool:
    """
    Verify binary file signature matches the declared invoice format.

    - PDF: starts with `%PDF-` (allowing optional leading whitespace/BOM)
    - PNG: starts with `\\x89PNG\\r\\n\\x1a\\n`
    - JPEG: starts with `\\xff\\xd8\\xff`
    - TIFF: starts with little-endian `II*\\x00` or big-endian `MM\\x00*`
    """
    if extension == ".pdf":
        return content.lstrip()[:5] == b"%PDF-"
    if extension == ".png":
        return content[:8] == b"\x89PNG\r\n\x1a\n"
    if extension in (".jpg", ".jpeg"):
        return content[:3] == b"\xff\xd8\xff"
    if extension in (".tif", ".tiff"):
        return content[:4] in (b"II*\x00", b"MM\x00*")
    return False


def _verify_image_integrity(content: bytes, extension: str) -> None:
    """Use Pillow (when available) to verify image bytes decode without corruption."""
    if extension not in (".jpg", ".jpeg", ".png", ".tif", ".tiff"):
        return
    try:
        from PIL import Image
    except ImportError:
        return

    try:
        with Image.open(io.BytesIO(content)) as img:
            img.verify()
    except Exception as exc:
        raise BadRequestException(
            f"Uploaded image file is corrupted or unreadable ({type(exc).__name__})."
        ) from exc


def validate_invoice_file_bytes(
    *,
    filename: str | None,
    content: bytes,
    allowed_extensions: set[str],
    max_size_bytes: int,
) -> ValidatedFileResult:
    """
    Validate extension, non-empty content, max size, magic bytes, and compute SHA-256.
    """
    sanitized = sanitize_filename(filename)
    extension = Path(sanitized).suffix.lower()

    if extension not in allowed_extensions or extension not in EXTENSION_TO_MIME:
        allowed_str = ", ".join(sorted(allowed_extensions))
        raise BadRequestException(
            f"Unsupported file type '{extension or 'unknown'}'. Allowed formats: {allowed_str}."
        )

    size_bytes = len(content)
    if size_bytes == 0:
        raise BadRequestException("Uploaded file is empty (0 bytes).")
    if size_bytes > max_size_bytes:
        max_mb = max_size_bytes // (1024 * 1024)
        raise BadRequestException(
            f"File exceeds maximum allowed size of {max_mb} MB."
        )

    if not matches_magic_bytes(content, extension):
        raise BadRequestException(
            f"File content signature does not match the '{extension}' file extension."
        )

    _verify_image_integrity(content, extension)

    sha256_hex = hashlib.sha256(content).hexdigest()
    return ValidatedFileResult(
        original_filename=Path(filename or sanitized).name[:255],
        sanitized_filename=sanitized,
        extension=extension,
        detected_mime_type=EXTENSION_TO_MIME[extension],
        file_size_bytes=size_bytes,
        file_sha256=sha256_hex,
    )
