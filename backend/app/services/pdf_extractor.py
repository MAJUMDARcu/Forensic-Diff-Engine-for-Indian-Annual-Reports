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
from app.services.document_intelligence import (
    classify_page_content,
    compute_ocr_noise_ratio,
    is_rapidocr_available,
    is_tesseract_available as _di_tesseract_available,
    ocr_pdf_page_hybrid,
)

try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None


CID_PATTERN = re.compile(r"\(cid:\d+\)")
WORD_PATTERN = re.compile(r"[A-Za-z0-9]{2,}")

HIGH_VALUE_SCAN_RE = re.compile(
    r"independent\s+auditor['’]?s['’]?\s+report|qualified\s+opinion|adverse\s+opinion|disclaimer\s+of\s+opinion|"
    r"(?:standalone|consolidated)?\s*balance\s+sheet|statement\s+of\s+assets\s+and\s+liabilities|"
    r"statement\s+of\s+profit\s*(?:and|&)\s*loss|profit\s*(?:and|&)\s*loss\s+account|"
    r"cash\s+f[lj1]ow\s+statement|statement\s+of\s+cash\s+f[lj1]ows|form\s+[ab]\s*[-–:]|"
    r"significant\s+accounting\s+polic|notes\s+to\s+(?:the\s+)?(?:standalone|consolidated)?\s*financial|"
    r"note\s+\d+\s*[:.\-]?\s*(?:related\s+part|contingent\s+liabilit)|"
    r"ind\s+as\s+24\s*[-–:]|contingent\s+liabilit(?:y|ies)\s+a[mn]o?\s+commitments",
    re.I,
)


@dataclass
class PageExtraction:
    """Extracted text, tables, bounding boxes, and quality metrics for a single PDF page."""

    page_number: int
    text: str
    tables: list[list[list[str]]] = field(default_factory=list)
    char_count: int = 0
    is_scanned_candidate: bool = False
    ocr_applied: bool = False
    extraction_quality: float = 1.0
    warnings: list[str] = field(default_factory=list)
    page_type: str = "native_text"
    ocr_method: str = "native"
    bounding_boxes: list[dict] = field(default_factory=list)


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
    """Check whether Tesseract or RapidOCR offline neural engine is available."""
    if is_rapidocr_available():
        return True
    if pytesseract is None:
        return False
    return shutil.which("tesseract") is not None


def _score_page_quality(
    text: str,
    is_scanned_candidate: bool,
    ocr_applied: bool,
    ocr_available: bool,
    embedded_noise_ratio: float = 0.0,
) -> tuple[float, list[str]]:
    """Compute a 0.0-1.0 extraction quality score for a single page."""
    warnings: list[str] = []
    if not text or len(text.strip()) < 15:
        if is_scanned_candidate and not ocr_available:
            warnings.append("Page appears scanned/image-only and local OCR engine is unavailable.")
            return 0.15, warnings
        warnings.append("Minimal or empty text extracted from page.")
        return 0.25, warnings

    cid_matches = len(CID_PATTERN.findall(text))
    total_chars = max(len(text), 1)
    cid_ratio = (cid_matches * 8) / total_chars

    words = WORD_PATTERN.findall(text)
    alpha_chars = sum(1 for ch in text if ch.isalnum() or ch.isspace() or ch in ".,;:%()-₹$/")
    printable_ratio = alpha_chars / total_chars
    noise_now = compute_ocr_noise_ratio(text)

    score = 1.0
    if cid_ratio > 0.05:
        score -= min(0.5, cid_ratio * 2.0)
        warnings.append("Detected CID-encoded glyph artifacts; font mapping may be incomplete.")
    if printable_ratio < 0.78:
        score -= (0.78 - printable_ratio) * 1.4
        warnings.append("High ratio of non-standard symbols detected.")
    if noise_now >= 0.032:
        score -= min(0.45, noise_now * 4.5)
        warnings.append(f"Embedded OCR character noise detected (noise_ratio={noise_now:.3f}).")
    if len(words) < 15:
        score -= 0.25
        warnings.append("Very low word count on page.")
    if ocr_applied:
        score = min(score, 0.86)
        warnings.append("Text reconstructed via OpenCV + RapidOCR hybrid pipeline.")
    elif is_scanned_candidate or embedded_noise_ratio >= 0.032:
        score = min(score, 0.62)
        warnings.append("Page is a raster scan with degraded text clarity.")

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
    """Extract text, tables, bounding boxes, and OpenCV+RapidOCR reconstructions from a PDF."""
    ocr_avail = is_tesseract_available()
    pages: list[PageExtraction] = []
    scanned_pages = 0
    ocr_used_count = 0
    doc_warnings: list[str] = []

    fitz_doc = fitz.open(str(pdf_path))
    try:
        total_pages = len(fitz_doc)
        limit = min(total_pages, max_pages) if max_pages else total_pages

        # Pre-scan page classifications across document so continuation Note pages around anchors also get OCR'd
        raw_infos: list[tuple[str, int, object]] = []
        anchor_high_value_pages: set[int] = set()
        for idx in range(limit):
            fitz_page = fitz_doc[idx]
            raw_text = fitz_page.get_text("text", sort=True) or ""
            clean_text = sanitize_untrusted_text(raw_text)
            image_count = len(fitz_page.get_images(full=False))
            cls = classify_page_content(idx + 1, clean_text, image_count)
            raw_infos.append((clean_text, image_count, cls))
            if cls.should_run_ocr and HIGH_VALUE_SCAN_RE.search(clean_text[:950]):
                anchor_high_value_pages.add(idx)
                # Expand continuation pages ONLY for multi-page Note headings (RPT, Contingent, Policies)
                if re.search(r"note\s+\d+\s*[:.\-]?\s*(?:related\s+part|contingent)|notes\s+to\s+the\s+.*financial", clean_text[:950], re.I):
                    for p_off in (1, 2, 3):
                        if idx + p_off < limit:
                            anchor_high_value_pages.add(idx + p_off)

        # Open pdfplumber lazily for table extraction on pages with native/mixed text
        plumber_doc = pdfplumber.open(str(pdf_path))
        try:
            for idx in range(limit):
                clean_text, image_count, cls = raw_infos[idx]
                char_count = len(clean_text)
                is_scanned_candidate = cls.page_type in {"scanned", "low_quality_ocr_scan"}
                if is_scanned_candidate:
                    scanned_pages += 1

                ocr_applied = False
                ocr_method = cls.page_type
                page_bboxes: list[dict] = []

                should_re_ocr = ocr_avail and (
                    cls.page_type == "scanned"
                    or (cls.page_type == "low_quality_ocr_scan" and (idx in anchor_high_value_pages or cls.embedded_quality <= 0.23 or limit <= 16))
                )
                if should_re_ocr:
                    is_stmt = bool(
                        re.search(r"balance\s+sheet|profit\s*(?:and|&)\s*loss|cash\s+f[lj1]ow|assets\s+and\s+liabilities", clean_text[:800], re.I)
                    )
                    render_dpi = 240 if (is_stmt or cls.embedded_quality <= 0.23) else 160
                    try:
                        # Reuse SQLite PageExtractionCache across uploads/re-runs when available
                        from app.services.extraction_providers import ExtractionRouter
                        _cache_router = ExtractionRouter(use_cache=True)
                        _fhash = _cache_router._get_file_hash(pdf_path)
                        _ckey = f"pdf_extractor_ocr_{render_dpi}dpi"
                        _cached = _cache_router._get_cache_entry(_fhash, idx + 1, _ckey)
                        if _cached is not None and _cached.text:
                            clean_text = sanitize_untrusted_text(_cached.text)
                            char_count = len(clean_text)
                            ocr_applied = True
                            ocr_used_count += 1
                            ocr_method = f"opencv_{render_dpi}dpi_rapidocr_cached"
                            page_bboxes = [
                                {"x0": round(b[0], 1), "y0": round(b[1], 1), "x1": round(b[2], 1), "y1": round(b[3], 1), "text": b[4]}
                                for b in _cached.word_boxes[:120]
                            ]
                        else:
                            w_boxes, ocr_text, _, _ = ocr_pdf_page_hybrid(
                                pdf_path, idx, dpi=render_dpi, mode="deskew_300dpi"
                            )
                            if ocr_text and len(ocr_text.strip()) >= max(20, int(char_count * 0.35)):
                                clean_text = sanitize_untrusted_text(ocr_text)
                                char_count = len(clean_text)
                                ocr_applied = True
                                ocr_used_count += 1
                                ocr_method = f"opencv_{render_dpi}dpi_rapidocr"
                                page_bboxes = [
                                    {
                                        "x0": round(b.x0, 1),
                                        "y0": round(b.y0, 1),
                                        "x1": round(b.x1, 1),
                                        "y1": round(b.y1, 1),
                                        "text": b.text,
                                    }
                                    for b in w_boxes[:120]
                                ]
                                from app.services.extraction_providers import ProviderPageResult
                                _cache_router._put_cache_entry(
                                    _fhash,
                                    ProviderPageResult(
                                        provider_name=_ckey,
                                        page_number=idx + 1,
                                        text=clean_text,
                                        word_boxes=[(b.x0, b.y0, b.x1, b.y1, b.text) for b in w_boxes[:600]],
                                        confidence=0.84,
                                    ),
                                )
                    except Exception as exc:
                        logger.warning("Hybrid OCR fallback failed on page %d of %s: %s", idx + 1, pdf_path.name, exc)

                if not page_bboxes:
                    raw_words = fitz_doc[idx].get_text("words") or []
                    page_bboxes = [
                        {"x0": round(w[0], 1), "y0": round(w[1], 1), "x1": round(w[2], 1), "y1": round(w[3], 1), "text": w[4]}
                        for w in raw_words[:120]
                        if w[4].strip()
                    ]

                # Extract tables using pdfplumber ONLY on native/mixed text pages (raster scans lack vector tables)
                extracted_tables: list[list[list[str]]] = []
                if cls.page_type in {"native_text", "mixed_content"}:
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
                    clean_text,
                    is_scanned_candidate,
                    ocr_applied,
                    ocr_avail,
                    embedded_noise_ratio=cls.ocr_noise_ratio,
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
                        page_type=cls.page_type,
                        ocr_method=ocr_method,
                        bounding_boxes=page_bboxes,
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
