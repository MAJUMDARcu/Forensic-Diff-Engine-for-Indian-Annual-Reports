"""Phase 3 & 4: Modular Multi-Engine Extraction Providers, Router, Content-Addressed Cache, and Bounded Recovery."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import hashlib
import os
from pathlib import Path
import shutil
from time import perf_counter

import pdfplumber
import pymupdf as fitz

try:
    import pymupdf4llm
except ImportError:  # pragma: no cover
    pymupdf4llm = None

try:
    import pytesseract
    from PIL import Image
    import pypdfium2 as pdfium
except ImportError:  # pragma: no cover
    pytesseract = None
    Image = None
    pdfium = None

from app.core.logging_config import logger
from app.core.security import sanitize_untrusted_text
from app.services.document_intelligence import ocr_pdf_page_hybrid


@dataclass
class ProviderPageResult:
    """Normalized page extraction output returned by any document extraction provider."""

    provider_name: str
    page_number: int
    text: str
    word_boxes: list[tuple[float, float, float, float, str]] = field(default_factory=list)
    tables: list[list[list[str]]] = field(default_factory=list)
    confidence: float = 0.0
    latency_ms: float = 0.0
    cached: bool = False
    error: str | None = None


class ExtractionProvider(ABC):
    """Abstract interface for pluggable PDF page extraction engines."""

    provider_name: str = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True if underlying library/binary is ready offline without paid keys."""

    @abstractmethod
    def extract_page(self, pdf_path: Path, page_index: int, **kwargs) -> ProviderPageResult:
        """Extract normalized text, tables, and optional positional word boxes for one PDF page."""


class PyMuPDFNativeProvider(ExtractionProvider):
    provider_name = "pymupdf_native"

    def is_available(self) -> bool:
        return True

    def extract_page(self, pdf_path: Path, page_index: int, **kwargs) -> ProviderPageResult:
        t0 = perf_counter()
        doc = fitz.open(str(pdf_path))
        try:
            page = doc[page_index]
            raw_text = sanitize_untrusted_text(page.get_text("text", sort=True) or "")
            raw_words = page.get_text("words") or []
            word_boxes = [(float(w[0]), float(w[1]), float(w[2]), float(w[3]), str(w[4])) for w in raw_words if str(w[4]).strip()]
            conf = 0.98 if len(raw_text) >= 80 else (0.55 if word_boxes else 0.10)
            return ProviderPageResult(
                provider_name=self.provider_name,
                page_number=page_index + 1,
                text=raw_text,
                word_boxes=word_boxes,
                confidence=conf,
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:
            return ProviderPageResult(
                provider_name=self.provider_name,
                page_number=page_index + 1,
                text="",
                confidence=0.0,
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
                error=str(exc),
            )
        finally:
            doc.close()


class PyMuPDFLayoutProvider(ExtractionProvider):
    """Layout-aware Markdown and column structure extractor backed by installed `pymupdf4llm`."""

    provider_name = "pymupdf4llm_layout"

    def is_available(self) -> bool:
        return pymupdf4llm is not None

    def extract_page(self, pdf_path: Path, page_index: int, **kwargs) -> ProviderPageResult:
        t0 = perf_counter()
        if pymupdf4llm is None:
            return ProviderPageResult(self.provider_name, page_index + 1, "", error="pymupdf4llm not installed")
        doc = fitz.open(str(pdf_path))
        try:
            md_txt = pymupdf4llm.to_markdown(doc, pages=[page_index], show_progress=False) or ""
            clean = sanitize_untrusted_text(md_txt)
            # Parse markdown pipe tables if produced by layout engine
            tables: list[list[list[str]]] = []
            cur_tbl: list[list[str]] = []
            for ln in clean.splitlines():
                s = ln.strip()
                if s.startswith("|") and s.endswith("|"):
                    if set(s.replace("|", "").replace("-", "").replace(":", "").strip()) == set():
                        continue
                    cur_tbl.append([c.strip() for c in s.strip("|").split("|")])
                elif cur_tbl:
                    tables.append(cur_tbl)
                    cur_tbl = []
            if cur_tbl:
                tables.append(cur_tbl)
            conf = 0.88 if len(clean) >= 80 else 0.35
            return ProviderPageResult(
                provider_name=self.provider_name,
                page_number=page_index + 1,
                text=clean,
                tables=tables,
                confidence=conf,
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:
            return ProviderPageResult(
                provider_name=self.provider_name,
                page_number=page_index + 1,
                text="",
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
                error=str(exc),
            )
        finally:
            doc.close()


class PdfPlumberTableProvider(ExtractionProvider):
    provider_name = "pdfplumber_tables"

    def is_available(self) -> bool:
        return True

    def extract_page(self, pdf_path: Path, page_index: int, **kwargs) -> ProviderPageResult:
        t0 = perf_counter()
        try:
            with pdfplumber.open(str(pdf_path)) as pdf:
                page = pdf.pages[page_index]
                txt = sanitize_untrusted_text(page.extract_text() or "")
                raw_tables = page.extract_tables() or []
                tables: list[list[list[str]]] = []
                for tbl in raw_tables:
                    cleaned = [
                        [sanitize_untrusted_text(cell or "") for cell in row]
                        for row in tbl
                        if row and any((cell or "").strip() for cell in row)
                    ]
                    if cleaned:
                        tables.append(cleaned)
                conf = 0.92 if tables else (0.70 if len(txt) >= 60 else 0.25)
                return ProviderPageResult(
                    provider_name=self.provider_name,
                    page_number=page_index + 1,
                    text=txt,
                    tables=tables,
                    confidence=conf,
                    latency_ms=round((perf_counter() - t0) * 1000.0, 2),
                )
        except Exception as exc:
            return ProviderPageResult(
                provider_name=self.provider_name,
                page_number=page_index + 1,
                text="",
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
                error=str(exc),
            )


class OpenCVRapidOCRProvider(ExtractionProvider):
    provider_name = "opencv_rapidocr"

    def is_available(self) -> bool:
        return True

    def extract_page(self, pdf_path: Path, page_index: int, **kwargs) -> ProviderPageResult:
        t0 = perf_counter()
        dpi = int(kwargs.get("dpi", 300))
        mode = str(kwargs.get("mode", "deskew_300dpi"))
        try:
            w_boxes, full_txt, _, _ = ocr_pdf_page_hybrid(pdf_path, page_index, dpi=dpi, mode=mode)
            tuples = [(b.x0, b.y0, b.x1, b.y1, b.text) for b in w_boxes]
            mean_c = (sum(b.confidence for b in w_boxes) / len(w_boxes)) if w_boxes else 0.0
            return ProviderPageResult(
                provider_name=f"{self.provider_name}_{mode}",
                page_number=page_index + 1,
                text=sanitize_untrusted_text(full_txt),
                word_boxes=tuples,
                confidence=round(mean_c, 3),
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:
            return ProviderPageResult(
                provider_name=f"{self.provider_name}_{mode}",
                page_number=page_index + 1,
                text="",
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
                error=str(exc),
            )


class TesseractFallbackProvider(ExtractionProvider):
    provider_name = "tesseract_ocr"

    def is_available(self) -> bool:
        return pytesseract is not None and pdfium is not None and shutil.which("tesseract") is not None

    def extract_page(self, pdf_path: Path, page_index: int, **kwargs) -> ProviderPageResult:
        t0 = perf_counter()
        if not self.is_available():
            return ProviderPageResult(self.provider_name, page_index + 1, "", error="Tesseract binary not installed")
        doc = pdfium.PdfDocument(str(pdf_path))
        try:
            bmp = doc[page_index].render(scale=300 / 72.0)
            pil_img = bmp.to_pil()
            txt = sanitize_untrusted_text(pytesseract.image_to_string(pil_img, lang="eng"))
            return ProviderPageResult(
                provider_name=self.provider_name,
                page_number=page_index + 1,
                text=txt,
                confidence=0.78 if len(txt) >= 40 else 0.2,
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
            )
        except Exception as exc:
            return ProviderPageResult(
                provider_name=self.provider_name,
                page_number=page_index + 1,
                text="",
                latency_ms=round((perf_counter() - t0) * 1000.0, 2),
                error=str(exc),
            )
        finally:
            doc.close()


class OptionalMultimodalAIProvider(ExtractionProvider):
    """Provider-independent optional cloud/local multimodal AI recovery adapter (DISABLED by default).

    Strict safety controls:
    - Never enabled unless explicit `user_authorized=True` and env var `FORENSIC_AI_API_KEY` is supplied.
    - Hard cost budget cap (`max_calls_per_doc`).
    - All document text treated as untrusted data inside delimited JSON recovery prompts.
    """

    provider_name = "optional_multimodal_ai"

    def __init__(self, user_authorized: bool = False, max_calls_per_doc: int = 3) -> None:
        self.user_authorized = user_authorized
        self.max_calls_per_doc = max_calls_per_doc
        self.calls_used = 0

    def is_available(self) -> bool:
        return bool(self.user_authorized and os.environ.get("FORENSIC_AI_API_KEY") and self.calls_used < self.max_calls_per_doc)

    def extract_page(self, pdf_path: Path, page_index: int, **kwargs) -> ProviderPageResult:
        if not self.user_authorized:
            return ProviderPageResult(
                self.provider_name,
                page_index + 1,
                "",
                error="Cloud multimodal AI disabled (explicit user authorization required for external transmission).",
            )
        if not os.environ.get("FORENSIC_AI_API_KEY"):
            return ProviderPageResult(
                self.provider_name,
                page_index + 1,
                "",
                error="Cloud multimodal AI unconfigured (no external API key supplied; baseline runs 100% offline).",
            )
        if self.calls_used >= self.max_calls_per_doc:
            return ProviderPageResult(
                self.provider_name,
                page_index + 1,
                "",
                error=f"Cloud multimodal AI budget limit reached ({self.max_calls_per_doc} calls/doc).",
            )
        self.calls_used += 1
        return ProviderPageResult(
            self.provider_name,
            page_index + 1,
            "",
            error="External multimodal endpoint invocation deferred to configured connector.",
        )


def _compute_file_sha_fast(pdf_path: Path) -> str:
    h = hashlib.sha256()
    with pdf_path.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


class ExtractionRouter:
    """Intelligent confidence-driven page extraction router with content-addressed SQLite caching & bounded recovery."""

    def __init__(self, use_cache: bool = True, max_recovery_attempts: int = 2, recovery_time_budget_sec: float = 20.0) -> None:
        self.native = PyMuPDFNativeProvider()
        self.layout = PyMuPDFLayoutProvider()
        self.tables = PdfPlumberTableProvider()
        self.ocr = OpenCVRapidOCRProvider()
        self.tesseract = TesseractFallbackProvider()
        self.use_cache = use_cache
        self.max_recovery_attempts = max_recovery_attempts
        self.recovery_time_budget_sec = recovery_time_budget_sec
        self._file_hash_cache: dict[str, str] = {}

    def _get_cache_entry(self, file_hash: str, page_number: int, provider_name: str) -> ProviderPageResult | None:
        if not self.use_cache:
            return None
        try:
            from sqlalchemy import select
            from app.database import session as db_session
            from app.models.db_models import PageExtractionCache

            with db_session.SessionLocal() as db:
                row = db.scalar(
                    select(PageExtractionCache).where(
                        PageExtractionCache.file_hash == file_hash,
                        PageExtractionCache.page_number == page_number,
                        PageExtractionCache.provider_name == provider_name,
                    )
                )
                if row:
                    boxes = [tuple(b) for b in (row.word_boxes_json or [])]
                    return ProviderPageResult(
                        provider_name=row.provider_name,
                        page_number=page_number,
                        text=row.text_content or "",
                        word_boxes=boxes,  # type: ignore[arg-type]
                        tables=row.tables_json or [],
                        confidence=float(row.confidence or 0.0),
                        cached=True,
                    )
        except Exception:
            pass
        return None

    def _put_cache_entry(self, file_hash: str, res: ProviderPageResult) -> None:
        if not self.use_cache or res.error or not res.text:
            return
        try:
            from sqlalchemy import select
            from app.database import session as db_session
            from app.models.db_models import PageExtractionCache

            with db_session.SessionLocal() as db:
                exists = db.scalar(
                    select(PageExtractionCache.id).where(
                        PageExtractionCache.file_hash == file_hash,
                        PageExtractionCache.page_number == res.page_number,
                        PageExtractionCache.provider_name == res.provider_name,
                    )
                )
                if exists:
                    return
                db.add(
                    PageExtractionCache(
                        file_hash=file_hash,
                        page_number=res.page_number,
                        provider_name=res.provider_name,
                        text_content=res.text,
                        word_boxes_json=[list(b) for b in res.word_boxes[:600]],
                        tables_json=res.tables[:20],
                        confidence=float(res.confidence),
                    )
                )
                db.commit()
        except Exception:
            pass

    def _get_file_hash(self, pdf_path: Path) -> str:
        key = str(pdf_path.resolve())
        if key not in self._file_hash_cache:
            self._file_hash_cache[key] = _compute_file_sha_fast(pdf_path)
        return self._file_hash_cache[key]

    def recover_page_bounded(
        self,
        pdf_path: Path,
        page_index: int,
        failure_category: str = "low_confidence",
    ) -> list[ProviderPageResult]:
        """Escalate ONLY a difficult/discrepant page through bounded alternative providers within time & retry limits."""
        t0 = perf_counter()
        results: list[ProviderPageResult] = []
        file_hash = self._get_file_hash(pdf_path)

        strategy_plan: list[tuple[ExtractionProvider, dict]] = []
        if failure_category in {"ocr_digit_corruption", "clipped_or_low_contrast", "reconciliation_mismatch"}:
            strategy_plan = [
                (self.ocr, {"dpi": 340, "mode": "clahe_unsharp"}),
                (self.ocr, {"dpi": 340, "mode": "adaptive_bin"}),
            ]
        elif failure_category in {"missing_table_borders", "header_alignment_failure"}:
            strategy_plan = [
                (self.layout, {}),
                (self.ocr, {"dpi": 320, "mode": "clahe_unsharp"}),
            ]
        else:
            strategy_plan = [
                (self.ocr, {"dpi": 300, "mode": "clahe_unsharp"}),
                (self.layout, {}),
            ]

        for attempt, (provider, kw) in enumerate(strategy_plan):
            if attempt >= self.max_recovery_attempts:
                break
            if (perf_counter() - t0) >= self.recovery_time_budget_sec:
                logger.warning("Recovery time budget (%.1fs) reached on page %d.", self.recovery_time_budget_sec, page_index + 1)
                break
            if not provider.is_available():
                continue

            cache_key = f"{provider.provider_name}_{kw.get('mode', 'std')}"
            cached_res = self._get_cache_entry(file_hash, page_index + 1, cache_key)
            if cached_res is not None:
                results.append(cached_res)
                continue

            try:
                res = provider.extract_page(pdf_path, page_index, **kw)
            except Exception as exc:
                logger.warning("Provider %s failed during recovery on p.%d: %s", provider.provider_name, page_index + 1, exc)
                res = ProviderPageResult(
                    provider_name=provider.provider_name,
                    page_number=page_index + 1,
                    text="",
                    confidence=0.0,
                    error=str(exc),
                )
            self._put_cache_entry(file_hash, res)
            results.append(res)

        return results
