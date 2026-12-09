"""PDF text, table, and quality extraction service with OCR fallback."""

from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil

import pymupdf as fitz  # PyMuPDF
import pdfplumber
import pypdfium2 as pdfium
from PIL import Image

from app.core.config import settings
from app.core.logging_config import logger
from app.core.security import sanitize_untrusted_text

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None


CID_PATTERN = re.compile(r"\(cid:\d+\)")
WORD_PATTERN = re.compile(r"[A-Za-z0-9]{2,}")


@dataclass
class PageExtraction:
    """Extracted text, tables, and quality metrics for a single PDF page."""

    page_number: int
    text: str
    tables: list[list[list[str]]] = field(default_factory=list)
    char_count: int = 0
    is_scanned_candidate: bool = False
    ocr_applied: bool = False
    extraction_quality: float = 1.0
    warnings: list[str] = field(default_factory=list)


@dataclass
class DocumentExtractionResult:
    """Aggregate extraction result for an entire annual report PDF."""

    page_count: int
    pages: list[PageExtraction]
    is_scanned: bool
    ocr_applied: bool
    ocr_available: bool
    extraction_quality_score: float
    quality_warnings: list[str]
    statement_scope: str


def is_tesseract_available() -> bool:
    """Check whether both pytesseract and a system tesseract binary are present."""
    if pytesseract is None:
        return False
    return shutil.which("tesseract") is not None


def _score_page_quality(text: str, is_scanned_candidate: bool, ocr_applied: bool, ocr_available: bool) -> tuple[float, list[str]]:
    """Compute a 0.0-1.0 extraction quality score for a single page."""
    warnings: list[str] = []
    if not text or len(text.strip()) < 15:
        if is_scanned_candidate and not ocr_available:
            warnings.append("Page appears scanned/image-only and local OCR binary is unavailable.")
            return 0.15, warnings
        warnings.append("Minimal or empty text extracted from page.")
        return 0.25, warnings

    cid_matches = len(CID_PATTERN.findall(text))
    total_chars = max(len(text), 1)
    cid_ratio = (cid_matches * 8) / total_chars

    words = WORD_PATTERN.findall(text)
    alpha_chars = sum(1 for ch in text if ch.isalnum() or ch.isspace() or ch in ".,;:%()-₹$/")
    printable_ratio = alpha_chars / total_chars

    score = 1.0
    if cid_ratio > 0.05:
        score -= min(0.5, cid_ratio * 2.0)
        warnings.append("Detected CID-encoded glyph artifacts; font mapping may be incomplete.")
    if printable_ratio < 0.78:
        score -= (0.78 - printable_ratio) * 1.4
        warnings.append("High ratio of non-standard symbols detected.")
    if len(words) < 15:
        score -= 0.25
        warnings.append("Very low word count on page.")
    if is_scanned_candidate and ocr_applied:
        score = min(score, 0.78)
        warnings.append("Text obtained via OCR fallback; minor character errors possible.")

    return round(max(0.05, min(1.0, score)), 3), warnings


def _run_ocr_on_page(pdf_path: Path, page_index: int) -> str:
    """Render a PDF page to an image with pypdfium2 and run Tesseract OCR."""
    if not is_tesseract_available() or pytesseract is None:
        return ""
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        page = pdf[page_index]
        bitmap = page.render(scale=2.0)
        pil_image: Image.Image = bitmap.to_pil()
        text = pytesseract.image_to_string(pil_image, lang="eng")
        return sanitize_untrusted_text(text)
    except Exception as exc:  # pragma: no cover
        logger.warning("OCR failed on page %d of %s: %s", page_index + 1, pdf_path.name, exc)
        return ""
    finally:
        pdf.close()


def _detect_statement_scope(pages: list[PageExtraction]) -> str:
    """Infer whether extracted report covers consolidated, standalone, or both scopes."""
    combined = "\n".join(p.text[:2500].lower() for p in pages)
    has_consolidated = "consolidated balance sheet" in combined or "consolidated financial statements" in combined
    has_standalone = "standalone balance sheet" in combined or "standalone financial statements" in combined
    if has_consolidated and has_standalone:
        return "mixed_consolidated_and_standalone"
    if has_consolidated:
        return "consolidated"
    if has_standalone:
        return "standalone"
    return "unspecified"


def extract_pdf_document(pdf_path: Path, max_pages: int | None = None) -> DocumentExtractionResult:
    """Extract text, tables, OCR fallback (when needed), and quality diagnostics from a PDF."""
    ocr_avail = is_tesseract_available()
    pages: list[PageExtraction] = []
    scanned_pages = 0
    ocr_used_count = 0
    doc_warnings: list[str] = []

    fitz_doc = fitz.open(str(pdf_path))
    try:
        total_pages = len(fitz_doc)
        limit = min(total_pages, max_pages) if max_pages else total_pages

        # Open pdfplumber lazily for table extraction on pages that contain tabular cues
        plumber_doc = pdfplumber.open(str(pdf_path))
        try:
            for idx in range(limit):
                fitz_page = fitz_doc[idx]
                raw_text = fitz_page.get_text("text") or ""
                clean_text = sanitize_untrusted_text(raw_text)
                char_count = len(clean_text)

                image_count = len(fitz_page.get_images(full=False))
                is_scanned_candidate = (
                    char_count < settings.scanned_text_threshold_chars_per_page and image_count > 0
                ) or char_count < 20

                ocr_applied = False
                if is_scanned_candidate:
                    scanned_pages += 1
                    if ocr_avail:
                        ocr_text = _run_ocr_on_page(pdf_path, idx)
                        if len(ocr_text) > char_count:
                            clean_text = ocr_text
                            char_count = len(clean_text)
                            ocr_applied = True
                            ocr_used_count += 1

                # Extract tables using pdfplumber
                extracted_tables: list[list[list[str]]] = []
                try:
                    p_page = plumber_doc.pages[idx]
                    raw_tables = p_page.extract_tables() or []
                    for tbl in raw_tables:
                        cleaned_rows = [
                            [sanitize_untrusted_text(cell or "") for cell in row]
                            for row in tbl
                            if row and any((cell or "").strip() for cell in row)
                        ]
                        if cleaned_rows:
                            extracted_tables.append(cleaned_rows)
                except Exception as exc:
                    logger.debug("Table extraction warning on page %d: %s", idx + 1, exc)

                q_score, page_warnings = _score_page_quality(
                    clean_text, is_scanned_candidate, ocr_applied, ocr_avail
                )
                pages.append(
                    PageExtraction(
                        page_number=idx + 1,
                        text=clean_text,
                        tables=extracted_tables,
                        char_count=char_count,
                        is_scanned_candidate=is_scanned_candidate,
                        ocr_applied=ocr_applied,
                        extraction_quality=q_score,
                        warnings=page_warnings,
                    )
                )
        finally:
            plumber_doc.close()
    finally:
        fitz_doc.close()

    if not pages:
        return DocumentExtractionResult(
            page_count=0,
            pages=[],
            is_scanned=False,
            ocr_applied=False,
            ocr_available=ocr_avail,
            extraction_quality_score=0.0,
            quality_warnings=["PDF contains zero readable pages."],
            statement_scope="unspecified",
        )

    is_scanned_doc = (scanned_pages / len(pages)) >= 0.35
    avg_quality = round(sum(p.extraction_quality for p in pages) / len(pages), 3)

    if is_scanned_doc and not ocr_avail:
        doc_warnings.append(
            "Scanned/image-based pages detected, but Tesseract OCR is not installed; missing text will not be flagged as removed disclosures."
        )
    if avg_quality < settings.min_extraction_quality:
        doc_warnings.append(
            f"Overall extraction quality ({avg_quality:.2f}) is below threshold ({settings.min_extraction_quality:.2f}). Forensic confidence reduced."
        )

    return DocumentExtractionResult(
        page_count=len(pages),
        pages=pages,
        is_scanned=is_scanned_doc,
        ocr_applied=ocr_used_count > 0,
        ocr_available=ocr_avail,
        extraction_quality_score=avg_quality,
        quality_warnings=doc_warnings,
        statement_scope=_detect_statement_scope(pages),
    )
