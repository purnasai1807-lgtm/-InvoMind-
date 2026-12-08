"""
OCR & Document Text Extraction Processor (Phase 5).

Pipeline:
1. Identify uploaded file format (PDF vs image).
2. For PDFs, inspect with PyMuPDF (`pymupdf`) to check whether selectable text exists.
3. Extract direct text when present (`pymupdf_text`).
4. When the PDF is scanned or the file is an image, preprocess using OpenCV
   (grayscale, upscaling, denoising, thresholding) and run Tesseract OCR.
"""

from dataclasses import dataclass
from pathlib import Path
import shutil

import cv2
import numpy as np
import pymupdf
import pytesseract


@dataclass(frozen=True)
class DocumentExtractionOutput:
    """Raw text extraction output before structured invoice parsing."""

    document_type: str  # "selectable_pdf" | "scanned_pdf" | "image"
    extraction_method: str  # "pymupdf_text" | "tesseract_ocr" | "ocr_unavailable"
    page_count: int
    raw_text: str
    source_confidence: float
    diagnostic_note: str | None = None


def preprocess_image_for_ocr(image_bytes: bytes) -> np.ndarray:
    """
    Preprocess an image using OpenCV to improve Tesseract OCR legibility.

    Steps:
    1. Decode bytes to color image array.
    2. Convert to grayscale.
    3. Upscale small images (< 1000 px height) with bicubic interpolation.
    4. Apply Gaussian blur to reduce scanner noise + Otsu binary thresholding.
    """
    buffer = np.frombuffer(image_bytes, dtype=np.uint8)
    img = cv2.imdecode(buffer, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Unable to decode image bytes with OpenCV.")

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    height, width = gray.shape[:2]
    if height < 1000 and width > 0:
        scale = min(2.0, 1200.0 / max(height, 1))
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)

    blurred = cv2.GaussianBlur(gray, (3, 3), 0)
    _, thresholded = cv2.threshold(
        blurred, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )
    return thresholded


def resolve_tesseract_binary(configured_cmd: str = "") -> str | None:
    """Find `tesseract` executable in config, PATH, or default Windows location."""
    if configured_cmd.strip() and Path(configured_cmd.strip()).exists():
        return configured_cmd.strip()
    found = shutil.which("tesseract")
    if found:
        return found
    default_win = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")
    if default_win.exists():
        return str(default_win)
    return None


def run_tesseract_ocr(
    preprocessed_image: np.ndarray,
    *,
    configured_cmd: str = "",
) -> tuple[str, float, str | None]:
    """
    Execute Tesseract OCR on a preprocessed OpenCV image array.

    Returns:
        `(extracted_text, confidence_0_to_1, optional_warning)`
    """
    binary = resolve_tesseract_binary(configured_cmd)
    if not binary:
        return (
            "",
            0.0,
            "Tesseract OCR executable is not installed on this machine; install Tesseract to process scanned documents.",
        )

    pytesseract.pytesseract.tesseract_cmd = binary
    data = pytesseract.image_to_data(
        preprocessed_image, output_type=pytesseract.Output.DICT
    )

    words: list[str] = []
    confidences: list[float] = []
    texts = data.get("text", [])
    confs = data.get("conf", [])

    for word, conf in zip(texts, confs):
        cleaned = str(word).strip()
        if cleaned:
            words.append(cleaned)
        try:
            numeric_conf = float(conf)
            if numeric_conf >= 0:
                confidences.append(numeric_conf)
        except (TypeError, ValueError):
            continue

    # Also run image_to_string to preserve line breaks critical for field regex parsing
    full_text = pytesseract.image_to_string(preprocessed_image)
    avg_conf = (sum(confidences) / len(confidences) / 100.0) if confidences else 0.65
    return full_text.strip(), round(max(0.0, min(0.99, avg_conf)), 3), None


class DocumentTextExtractor:
    """Extracts text from selectable PDFs, scanned PDFs, and invoice images."""

    def __init__(self, *, tesseract_cmd: str = "") -> None:
        self.tesseract_cmd = tesseract_cmd

    def extract_from_file(
        self, file_path: Path, extension: str
    ) -> DocumentExtractionOutput:
        """Inspect file type and extract text via PyMuPDF or OpenCV + Tesseract."""
        ext = extension.lower()
        if ext == ".pdf":
            return self._extract_pdf(file_path)
        return self._extract_image(file_path.read_bytes())

    def _extract_pdf(self, file_path: Path) -> DocumentExtractionOutput:
        with pymupdf.open(str(file_path)) as pdf_doc:
            page_count = len(pdf_doc)
            direct_pages = [page.get_text("text") for page in pdf_doc]
            combined_direct = "\n".join(direct_pages).strip()

            # If sufficient selectable characters exist, avoid lossy OCR
            if len(combined_direct) >= 40:
                return DocumentExtractionOutput(
                    document_type="selectable_pdf",
                    extraction_method="pymupdf_text",
                    page_count=page_count,
                    raw_text=combined_direct,
                    source_confidence=0.95,
                )

            # Scanned PDF: render pages at 250 DPI and run OpenCV + Tesseract OCR
            ocr_texts: list[str] = []
            ocr_confs: list[float] = []
            notes: list[str] = []

            for page in pdf_doc:
                pix = page.get_pixmap(dpi=250)
                img_bytes = pix.tobytes("png")
                preprocessed = preprocess_image_for_ocr(img_bytes)
                page_text, page_conf, warning = run_tesseract_ocr(
                    preprocessed, configured_cmd=self.tesseract_cmd
                )
                if warning:
                    notes.append(warning)
                if page_text:
                    ocr_texts.append(page_text)
                    ocr_confs.append(page_conf)

            if ocr_texts:
                mean_conf = sum(ocr_confs) / len(ocr_confs)
                return DocumentExtractionOutput(
                    document_type="scanned_pdf",
                    extraction_method="tesseract_ocr",
                    page_count=page_count,
                    raw_text="\n\n".join(ocr_texts),
                    source_confidence=round(mean_conf, 3),
                    diagnostic_note=notes[0] if notes else None,
                )

            return DocumentExtractionOutput(
                document_type="scanned_pdf",
                extraction_method="ocr_unavailable" if notes else "tesseract_ocr",
                page_count=page_count,
                raw_text=combined_direct,
                source_confidence=0.0 if not combined_direct else 0.4,
                diagnostic_note=notes[0]
                if notes
                else "No text could be extracted from the scanned PDF.",
            )

    def _extract_image(self, image_bytes: bytes) -> DocumentExtractionOutput:
        preprocessed = preprocess_image_for_ocr(image_bytes)
        text, conf, warning = run_tesseract_ocr(
            preprocessed, configured_cmd=self.tesseract_cmd
        )
        return DocumentExtractionOutput(
            document_type="image",
            extraction_method="ocr_unavailable" if (warning and not text) else "tesseract_ocr",
            page_count=1,
            raw_text=text,
            source_confidence=conf,
            diagnostic_note=warning,
        )
