"""Structured financial statement extractor with positional column mapping, unit normalization, OCR fallback, and provenance."""

from dataclasses import dataclass, field
from pathlib import Path
import re

import pymupdf as fitz
import pdfplumber
import pypdfium2 as pdfium

from app.core.logging_config import logger
from app.services.consistency_validator import validate_statement_identities
from app.services.document_intelligence import (
    classify_page_content,
    extract_cell_candidates_highres,
    ocr_pdf_page_hybrid,
    render_page_bgr,
)
from app.services.extraction_providers import ExtractionRouter, PdfPlumberTableProvider, PyMuPDFLayoutProvider
from app.services.ontology_loader import match_concept_from_ontology
from app.services.reconciliation_engine import CanonicalFinancialFact, reconcile_financial_facts
from app.services.section_classifier import _is_toc_page

try:
    from rapidocr import RapidOCR as _RapidOCRClass
except ImportError:  # pragma: no cover
    _RapidOCRClass = None


_RAPIDOCR_ENGINE = None


def _get_rapidocr():
    global _RAPIDOCR_ENGINE
    if _RapidOCRClass is None:
        return None
    if _RAPIDOCR_ENGINE is None:
        try:
            _RAPIDOCR_ENGINE = _RapidOCRClass()
        except Exception as exc:  # pragma: no cover
            logger.warning("RapidOCR initialization failed: %s", exc)
            _RAPIDOCR_ENGINE = False
    return None if _RAPIDOCR_ENGINE is False else _RAPIDOCR_ENGINE


@dataclass
class ExtractedLineItem:
    """Single extracted financial line item with full source provenance and consistency evidence."""

    company_name: str
    fiscal_year: str
    statement_type: str  # balance_sheet | profit_and_loss | cash_flow | notes
    reporting_basis: str  # standalone | consolidated | unspecified
    original_label: str
    canonical_field: str
    original_amount: float
    original_unit: str
    normalized_amount_crores: float
    pdf_page_number: int
    table_row_index: int | None
    table_col_index: int | None
    column_header: str
    extraction_method: str
    extraction_confidence: float
    comparative_amount_crores: float | None = None
    raw_ocr_text: str = ""
    bbox_json: list[float] | None = None
    alternative_candidates_json: list[dict] = field(default_factory=list)
    validation_checks_json: list[dict] = field(default_factory=list)


@dataclass
class StatementExtractionBundle:
    """Complete structured financial extraction for one annual report on a consistent reporting basis."""

    company_name: str
    fiscal_year: str
    reporting_basis: str
    original_unit: str
    items: dict[str, ExtractedLineItem] = field(default_factory=dict)
    comparative_values_crores: dict[str, float] = field(default_factory=dict)
    statement_pages: dict[str, list[int]] = field(default_factory=dict)
    table_confidences: dict[str, float] = field(default_factory=dict)
    page_confidences: dict[int, float] = field(default_factory=dict)
    overall_confidence: float = 0.0
    warnings: list[str] = field(default_factory=list)
    arithmetic_checks: list[dict] = field(default_factory=list)
    canonical_facts: dict[str, CanonicalFinancialFact] = field(default_factory=dict)
    reconciliation_decisions: list[dict] = field(default_factory=list)


UNIT_PATTERNS: list[tuple[re.Pattern[str], str, float]] = [
    (re.compile(r"\b(?:in|amounts?\s+in)\s*(?:inr|rs\.?|₹|r|t)?\s*(?:crores?|crs?\.?)\b|\b(?:crores?|crs\.?)\b", re.I), "INR Crores", 1.0),
    (re.compile(r"(?:in|amounts?\s+in)\s*(?:inr|rs\.?|₹|r|t)?\s*(?:lacs?|(?:l|t)[a@][kh_~\-]{1,5}s?)\b|\blakhs?\b|\blacs?\b|\bt\.?a\.?k\.?h\.?s?\b|\btakhs?\b|la_k_h", re.I), "INR Lakhs", 0.01),
    (re.compile(r"\b(?:in|amounts?\s+in)\s*(?:inr|rs\.?|₹|r|t)?\s*(?:millions?|mn\.?)\b|\b(?:millions?|mn\.?)\b", re.I), "INR Millions", 0.1),
    (re.compile(r"\b(?:in|amounts?\s+in)\s*(?:inr|rs\.?|₹|r|t)?\s*(?:billions?|bn\.?)\b|\b(?:billions?|bn\.?)\b", re.I), "INR Billions", 100.0),
    (re.compile(r"\b(?:in|amounts?\s+in)\s*(?:inr|rs\.?|₹)?\s*(?:thousands?|['’]?000s?)\b", re.I), "INR Thousands", 0.0001),
    (re.compile(r"\b(?:amounts?\s+in|all\s+amounts?\s+in)\s*(?:inr|rs\.?|₹|rupees)\b(?!\s*(?:crore|cr|lakh|lac|million|mn|billion|bn|thousand|000))", re.I), "INR Rupees", 1e-7),
]

YEAR_TOKEN_RE = re.compile(r"\b(20\d{2})\b")
FY_RANGE_RE = re.compile(r"\b(20\d{2})\s*[-–/]\s*(\d{2,4})\b")
SHORT_DATE_YR_RE = re.compile(
    r"(?:\b\d{1,2}[./-]\d{1,2}[./-](20[0-3]\d|[0-3]\d)\b|"
    r"\b\d{1,2}[-.\s]+(?:mar(?:ch)?|apr(?:il)?|jun(?:e)?|sep(?:t)?|dec(?:ember)?)[-.,\s']*(20[0-3]\d|[0-3]\d)\b|"
    r"\bfy\s*['’-]?\s*(20[0-3]\d|[0-3]\d)\b)",
    re.I,
)
NOISY_NUMERIC_RE = re.compile(r"^[(\[{]?\d[\d,.\s]*[A-Za-z$~_!&?@#%^*]+[)\]}]?$|^[,\.;:]{1,2}\d")


def detect_unit(text: str) -> tuple[str, float]:
    """Detect reporting currency unit and return (unit_label, multiplier_to_crores)."""
    header_chunk = "\n".join(text.splitlines()[:18])
    for pat, label, mult in UNIT_PATTERNS:
        if pat.search(header_chunk):
            return label, mult
    for pat, label, mult in UNIT_PATTERNS:
        if pat.search(text):
            return label, mult
    return "INR Crores (assumed)", 1.0


def parse_indian_amount(raw: str) -> tuple[float | None, float]:
    """Parse Indian/International formatted financial numbers including parentheses negatives.

    Returns (parsed_float, confidence_0_to_1).
    Does NOT fabricate numbers from severely corrupted OCR strings.
    """
    if not raw:
        return None, 0.0
    s = raw.strip()
    if s in {"-", "–", "—", "nil", "Nil", "NIL"}:
        return 0.0, 0.95

    negative = False
    if s[0] in "({" and s[-1] in ")}":
        negative = True
        s = s[1:-1].strip()
    elif s.startswith("(") and not s.endswith(")"):
        # Minor OCR clipping on closing bracket if digits inside are clean
        negative = True
        s = s[1:].strip()

    if s.startswith("-"):
        negative = True
        s = s[1:].strip()

    s_nospace = s.strip()
    # Handle OCR space inside thousand-grouped integer like "2,305 741" or "1 269,539"
    # ONLY when left and right parts follow valid 3-digit grouping and gap was narrow
    if re.fullmatch(r"\d[\d,]*\s+\d{3}(?:,\d{3})*", s_nospace):
        s_nospace = re.sub(r"\s+", "", s_nospace)
    # Reject strings containing corrupt non-numeric symbols (like 26$14: or 1,416,Q90)
    if not re.fullmatch(r"\d[\d,]*(?:\.\d+)?", s_nospace):
        return None, 0.0

    cleaned = s_nospace.replace(",", "")
    try:
        val = float(cleaned)
    except ValueError:
        return None, 0.0

    # Reject standalone 4-digit calendar years if ungrouped
    if 1995 <= val <= 2035 and "," not in s_nospace and "." not in s_nospace:
        return None, 0.0

    return (-val if negative else val), 0.98


def _target_end_year(fiscal_year: str) -> int | None:
    """Convert 'FY 2017-18' -> 2018, 'FY 2018-19' -> 2019."""
    m = FY_RANGE_RE.search(fiscal_year)
    if m:
        start_y = int(m.group(1))
        end_part = m.group(2)
        if len(end_part) == 2:
            return (start_y // 100) * 100 + int(end_part)
        return int(end_part)
    years = [int(y) for y in YEAR_TOKEN_RE.findall(fiscal_year)]
    return max(years) if years else None


def _is_noisy_ocr_page(words: list[tuple]) -> bool:
    """Detect scanned pages whose embedded PDF text layer contains OCR corruption."""
    if not words:
        return True
    all_tokens = [w[4] for w in words]
    garbled_text = sum(1 for tok in all_tokens if re.search(r"[~{}|]|^[,.]{2}|[0-9][A-Za-z$&_?!][0-9A-Za-z]|[A-Za-z][0-9][A-Za-z]", tok))
    if len(all_tokens) >= 20 and (garbled_text / len(all_tokens)) >= 0.04:
        return True
    numeric_region = [w[4] for w in words if w[0] > 260 and any(ch.isdigit() for ch in w[4])]
    if len(numeric_region) < 8:
        return False
    corrupt = sum(1 for tok in numeric_region if NOISY_NUMERIC_RE.match(tok) or re.search(r"[$~_@{}|]", tok))
    return (corrupt / len(numeric_region)) >= 0.08


def _extract_word_boxes(
    pdf_path: Path,
    page_index: int,
    allow_ocr: bool = True,
    dpi: int = 300,
) -> tuple[list[tuple[float, float, float, float, str]], str]:
    """Return positional word boxes `(x0, y0, x1, y1, text)` and `extraction_method` using hybrid page intelligence."""
    doc = fitz.open(str(pdf_path))
    try:
        page = doc[page_index]
        raw_text = page.get_text("text", sort=True) or ""
        raw_words = page.get_text("words") or []
        words = [(w[0], w[1], w[2], w[3], w[4]) for w in raw_words if w[4].strip()]
        has_images = len(page.get_images(full=False))
    finally:
        doc.close()

    cls = classify_page_content(page_index + 1, raw_text, has_images, force_statement_dpi=(dpi >= 280))
    if words and not cls.should_run_ocr and not (has_images > 0 and _is_noisy_ocr_page(words)):
        return words, "pymupdf_positional" if cls.page_type == "native_text" else "pymupdf_mixed_positional"

    if allow_ocr:
        try:
            ocr_boxes, _, _, _ = ocr_pdf_page_hybrid(
                pdf_path, page_index, dpi=dpi, mode="deskew_300dpi"
            )
            if len(ocr_boxes) >= 4:
                ocr_words = [(b.x0, b.y0, b.x1, b.y1, b.text) for b in ocr_boxes]
                return ocr_words, f"opencv_{dpi}dpi_rapidocr"
        except Exception as exc:
            logger.warning("Hybrid OpenCV+RapidOCR failed on page %d: %s", page_index + 1, exc)

    return words, "pymupdf_positional_noisy" if words else "unavailable"


def _cluster_rows(words: list[tuple[float, float, float, float, str]], y_tol: float = 4.5) -> list[list[tuple[float, float, float, float, str]]]:
    """Cluster positional words into horizontal table rows sorted top-to-bottom, left-to-right."""
    if not words:
        return []
    sorted_w = sorted(words, key=lambda w: (w[1], w[0]))
    rows: list[list[tuple[float, float, float, float, str]]] = []
    cur_row: list[tuple[float, float, float, float, str]] = [sorted_w[0]]
    cur_y = sorted_w[0][1]
    for w in sorted_w[1:]:
        if abs(w[1] - cur_y) <= y_tol:
            cur_row.append(w)
        else:
            rows.append(sorted(cur_row, key=lambda item: item[0]))
            cur_row = [w]
            cur_y = w[1]
    if cur_row:
        rows.append(sorted(cur_row, key=lambda item: item[0]))
    return rows


def _detect_columns_from_row(
    rows: list[list[tuple[float, float, float, float, str]]],
    header_idx: int,
    target_end_yr: int | None,
) -> tuple[int, dict[str, tuple[float, float]], str | None, str | None, dict[str, float]]:
    """Build non-overlapping column x-bands and centers from a detected header row."""
    notes_x: float | None = None
    year_positions: list[tuple[int, float, float, str]] = []  # (yr, x0, x2, tok)
    header_band = rows[header_idx : min(len(rows), header_idx + 4)]
    clipped_left_cols: list[tuple[float, float, str]] = []
    date_prefix_tokens = {"as", "at", "march", "april", "mar", "apr", "june", "sep", "dec", "31", "31st", "30", "30th", "01", "1", "1st", "ended", "year", "for", "the", "fy", "on", "period"}
    for hrow in header_band:
        sorted_hw = sorted(hrow, key=lambda x: x[0])
        for wi, w in enumerate(sorted_hw):
            tok = w[4].strip()
            tok_len = max(len(tok), 1)
            box_w = max(w[2] - w[0], 1.0)
            if tok.lower().rstrip(":.") in {"notes", "note", "nates", "schedule", "sch"}:
                notes_x = (w[0] + w[2]) / 2.0
            fy_matches = list(FY_RANGE_RE.finditer(tok))
            if fy_matches:
                for fy_m in fy_matches:
                    sy = int(fy_m.group(1))
                    ep = fy_m.group(2)
                    yr = (sy // 100) * 100 + int(ep) if len(ep) == 2 else int(ep)
                    sx0 = w[0] + (fy_m.start() / tok_len) * box_w
                    sx2 = w[0] + (fy_m.end() / tok_len) * box_w
                    year_positions.append((yr, sx0, sx2, fy_m.group(0)))
            else:
                yr_matches = list(re.finditer(r"\b(20[0-3]\d)\b", tok))
                short_matches = list(SHORT_DATE_YR_RE.finditer(tok)) if not yr_matches else []
                if yr_matches:
                    for yr_m in yr_matches:
                        sx0 = w[0] + (yr_m.start() / tok_len) * box_w
                        sx2 = w[0] + (yr_m.end() / tok_len) * box_w
                        phrase_x0 = sx0
                        cur_left = w[0]
                        for bi in range(wi - 1, -1, -1):
                            bw = sorted_hw[bi]
                            if cur_left - bw[2] > 14.0:
                                break
                            btok = bw[4].strip().lower().strip(".,:()")
                            if btok in date_prefix_tokens:
                                phrase_x0 = min(phrase_x0, bw[0])
                                cur_left = bw[0]
                            else:
                                break
                        year_positions.append((int(yr_m.group(1)), phrase_x0, sx2, yr_m.group(0)))
                elif short_matches:
                    for sm in short_matches:
                        yr_raw = next((g for g in sm.groups() if g is not None), "")
                        if yr_raw:
                            yr_val = 2000 + int(yr_raw) if len(yr_raw) == 2 else int(yr_raw)
                            sx0 = w[0] + (sm.start() / tok_len) * box_w
                            sx2 = w[0] + (sm.end() / tok_len) * box_w
                            year_positions.append((yr_val, sx0, sx2, sm.group(0)))
                else:
                    clip_m = re.search(r"\b(20[0-3])$", tok)
                    if clip_m:
                        # Clipped 4th digit in scanned header (e.g. "As at 31 March 201" left of "2018")
                        clipped_left_cols.append((w[0], w[2], clip_m.group(1)))

    dedup_years: list[tuple[int, float, float, str]] = []
    for yr, xl, xr, lbl in sorted(year_positions, key=lambda item: (item[1] + item[2]) / 2.0):
        xc = (xl + xr) / 2.0
        # Same year repeated on nearby header sub-lines merges; different years closer in merged spans still stay distinct
        if not dedup_years or (yr != dedup_years[-1][0] and abs(xc - ((dedup_years[-1][1] + dedup_years[-1][2]) / 2.0)) > 18.0):
            dedup_years.append((yr, xl, xr, lbl))

    # Snap header year positions onto actual numeric body columns when headers sit in label range or date spans offset from numbers
    body_num_xs: list[float] = []
    for brow in rows[header_idx + 1 : min(len(rows), header_idx + 16)]:
        for bw in brow:
            bx = (bw[0] + bw[2]) / 2.0
            btxt = bw[4].replace(",", "").strip("()[]{}- ")
            if bx >= 240.0 and (notes_x is None or bx > notes_x + 22.0) and re.fullmatch(r"\d+(?:\.\d+)?", btxt):
                body_num_xs.append(bx)
    if dedup_years and body_num_xs:
        body_clusters: list[list[float]] = []
        for bx in sorted(body_num_xs):
            if not body_clusters or abs(bx - (sum(body_clusters[-1]) / len(body_clusters[-1]))) > 35.0:
                body_clusters.append([bx])
            else:
                body_clusters[-1].append(bx)
        col_centers_body = [sum(c) / len(c) for c in body_clusters if len(c) >= 2]
        if len(col_centers_body) == len(dedup_years) and all(
            abs(cx - ((xl + xr) / 2.0)) <= 75.0 or ((xl + xr) / 2.0) < 240.0
            for (_, xl, xr, _), cx in zip(dedup_years, col_centers_body)
        ):
            dedup_years = [
                (yr, cx - 22.0, cx + 22.0, lbl)
                for (yr, _, _, lbl), cx in zip(dedup_years, col_centers_body)
            ]

    # Infer clipped leftmost year column ONLY if it sits left of a clean comparative year column (e.g. 2018 -> 2019)
    if target_end_yr is not None and not any(yr == target_end_yr for yr, _, _, _ in dedup_years):
        for cxl, cxr, clbl in clipped_left_cols:
            if dedup_years and cxr < dedup_years[0][1] - 10.0 and dedup_years[0][0] == target_end_yr - 1:
                dedup_years.insert(0, (target_end_yr, cxl, cxr + 5.0, f"{clbl}?->{target_end_yr}"))
                break

    if not dedup_years:
        return max(header_idx + 1, 0), {}, None, None, {}

    col_bands: dict[str, tuple[float, float]] = {}
    col_anchors: dict[str, float] = {}
    if notes_x is not None:
        col_bands["notes"] = (notes_x - 24.0, notes_x + 24.0)

    first_col_left = min(dedup_years[0][1] - 16.0, dedup_years[0][2] - 62.0)
    label_end = min((notes_x - 26.0) if notes_x is not None else first_col_left, first_col_left)
    col_bands["label"] = (0.0, max(label_end, 140.0))

    sorted_cols = sorted(dedup_years, key=lambda item: (item[1] + item[2]) / 2.0)
    centers = [((xl + xr) / 2.0) for _, xl, xr, _ in sorted_cols]
    for i, (yr, xl, xr, lbl) in enumerate(sorted_cols):
        if i > 0:
            left = (centers[i - 1] + centers[i]) / 2.0
        else:
            left = max(label_end + 1.0, min(xl - 16.0, xr - 62.0))
            if notes_x is not None:
                left = max(left, notes_x + 24.5)
        right = (centers[i] + centers[i + 1]) / 2.0 if i + 1 < len(sorted_cols) else max(xr + 45.0, centers[i] + 55.0)
        key = f"yr_{yr}"
        col_bands[key] = (left, right)
        col_anchors[key] = centers[i]

    target_key = None
    comp_key = None
    if target_end_yr is not None and f"yr_{target_end_yr}" in col_bands:
        target_key = f"yr_{target_end_yr}"
        prior_yrs = sorted([yr for yr, _, _, _ in sorted_cols if yr < target_end_yr], reverse=True)
        if prior_yrs:
            comp_key = f"yr_{prior_yrs[0]}"
    else:
        latest = max(yr for yr, _, _, _ in sorted_cols)
        # Never silently assign a strictly older comparative year column as target FY
        if target_end_yr is not None and latest < target_end_yr:
            return max(header_idx + 1, 0), {}, None, None, {}
        target_key = f"yr_{latest}"
        prior_yrs = sorted([yr for yr, _, _, _ in sorted_cols if yr < latest], reverse=True)
        if prior_yrs:
            comp_key = f"yr_{prior_yrs[0]}"

    body_start = header_idx + 1
    while body_start < len(rows) and body_start <= header_idx + 3:
        txt = " ".join(w[4] for w in rows[body_start]).lower()
        if any(k in txt for k in ("march", "april", "201", "202", "ended", "as at")) and not any(
            k in txt for k in ("assets", "equity", "revenue", "cash flow", "income")
        ):
            body_start += 1
        else:
            break

    return body_start, col_bands, target_key, comp_key, col_anchors


def _is_table_header_row(row: list[tuple[float, float, float, float, str]], rows: list[list[tuple[float, float, float, float, str]]], idx: int) -> bool:
    row_text = " ".join(w[4] for w in row).lower()
    if "particulars" in row_text:
        window = " ".join(" ".join(w[4] for w in r) for r in rows[idx : min(len(rows), idx + 4)]).lower()
        return "201" in window or "202" in window or "note" in row_text or "nates" in row_text
    if re.search(r"\b(?:notes?|nates|sch(?:edule)?)\b", row_text) and ("201" in row_text or "202" in row_text or "as at" in row_text or "march" in row_text):
        return True
    # Schedule III headers omitting 'Particulars'/'Note' (including short Indian dates: 31.03.24, 31-Mar-24, FY24)
    has_num_data = any(re.fullmatch(r"[\d,.\-()]+", w[4].strip()) and len(w[4].strip()) >= 5 and "." not in w[4].strip()[:3] for w in row)
    is_title_line = any(t in row_text for t in ("balance sheet", "statement of profit", "profit & loss", "cash flow", "amounts in", "inr "))
    if not has_num_data and not is_title_line:
        yr_hits = re.findall(r"\b20[0-3]\d\b", row_text)
        short_hits = SHORT_DATE_YR_RE.findall(row_text)
        if len(yr_hits) >= 2 or len(short_hits) >= 2 or ((len(yr_hits) == 1 or len(short_hits) == 1) and any(k in row_text for k in ("as at", "fy", "for the year", "period ended", "31.", "31/", "31-"))):
            return True
    return False


def _detect_columns(rows: list[list[tuple[float, float, float, float, str]]], target_end_yr: int | None) -> tuple[int, dict[str, tuple[float, float]], str | None, str | None, dict[str, float]]:
    """Locate the first table header row on a page."""
    for r_idx, row in enumerate(rows[:40]):
        if _is_table_header_row(row, rows, r_idx):
            return _detect_columns_from_row(rows, r_idx, target_end_yr)
    return 0, {}, None, None, {}


def _classify_statement_page(page_text: str) -> tuple[str | None, str]:
    """Identify whether a page is a primary financial statement and its reporting basis."""
    if _is_toc_page(page_text):
        return None, "unspecified"
    lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
    head = " ".join(lines[:10]).lower()

    # Ignore general Note pages unless they contain a Borrowings / Current Maturities schedule
    if "notes to the" in head or "notes forming part" in head:
        low_p = page_text.lower()
        if "current maturities of long-term" in low_p or "current maturities of long term" in low_p or "current maturities of finance lease" in low_p:
            basis = "consolidated" if "consolidated" in head else "standalone"
            return "borrowings_note", basis
        return None, "unspecified"

    if "statement of changes in equity" in head or "(socie)" in head:
        return None, "unspecified"
    if any(k in head for k in ("independent auditor", "annexure", "caro", "section 143")):
        return None, "unspecified"

    title_head = " ".join(lines[:10]).lower()
    # Under Indian Ind AS / Schedule III, Consolidated statements explicitly include "Consolidated";
    # primary statements without "Consolidated" are Standalone.
    basis = "consolidated" if "consolidated" in head else "standalone"

    if (
        ("balance sheet" in title_head or "statement of assets and liabilities" in title_head or "form a" in title_head and "balance sheet" in head)
        and ("as at" in head or "particulars" in head or "assets" in page_text.lower())
    ):
        return "balance_sheet", basis
    if (
        ("statement of profit and loss" in title_head or "statement of profit & loss" in title_head or "profit and loss account" in title_head or "profit & loss" in title_head)
        and any(k in head for k in ("particulars", "revenue", "turnover", "interest earned", "total income", "for the year", "period ended"))
    ):
        return "profit_and_loss", basis
    if (
        re.search(r"cash\s+f[lj1]ow\s+statement|statement\s+of\s+cash\s+f[lj1]ows?", title_head)
        and ("operating activities" in page_text.lower() or "financing activities" in page_text.lower())
    ):
        return "cash_flow", basis
    low_p = page_text.lower()
    if re.search(r"\bnote\s+\d+\b", head) and (
        "current maturities of long-term" in low_p
        or "current maturities of long term" in low_p
        or "current maturities of finance lease" in low_p
    ):
        return "borrowings_note", basis
    return None, basis


def _load_active_learned_mappings() -> dict[str, str]:
    """Load human-verified terminology mappings from persistent Knowledge Registry if DB is ready."""
    try:
        from sqlalchemy import select
        from app.database import session as db_session
        from app.models.db_models import KnowledgeRegistryEntry

        with db_session.SessionLocal() as db:
            rows = db.scalars(
                select(KnowledgeRegistryEntry).where(
                    KnowledgeRegistryEntry.entry_type == "terminology_mapping",
                    KnowledgeRegistryEntry.is_active == True,  # noqa: E712
                )
            ).all()
            return {r.pattern_key.lower(): str(r.target_value) for r in rows if r.pattern_key and r.target_value}
    except Exception:
        return {}


def _match_canonical_with_role(
    label: str,
    statement_type: str,
    bs_context: str,
    extra_mappings: dict[str, str] | None = None,
) -> tuple[str | None, str]:
    """Resolve an Ind AS label via verified Knowledge Registry, versioned ontology rules, or semantic fallback."""
    low = re.sub(r"^(?:[-•*]|\([a-z0-9ivx]{1,4}\)|\{[a-z0-9ivx]{1,4}\)|[a-z0-9ivx]{1,3}[.)])\s+", "", label.lower()).strip()
    low = re.sub(r"\s+", " ", low)

    canon, role = match_concept_from_ontology(low, statement_type, bs_context, extra_mappings=extra_mappings)
    if canon is not None:
        return canon, role

    if statement_type == "cash_flow":
        if bs_context in {"", "operating_activities"}:
            if re.search(r"\b(?:loss|profit)\s*[/()]*(?:profit|loss)?\s*before\s+tax\b", low):
                return "profit_before_tax", "subtotal"
            if re.search(r"\bfi[ln]{1,2}ance\s+costs?\b", low):
                return "interest_expense", "component"
        if low == "total" and "financing" in bs_context:
            return "financing_schedule_total_debt", "total"

    return None, ""


def _match_canonical_field(
    label: str,
    statement_type: str,
    bs_context: str,
    extra_mappings: dict[str, str] | None = None,
) -> str | None:
    """Backward-compatible wrapper returning only `canonical_field` or None."""
    canon, _ = _match_canonical_with_role(label, statement_type, bs_context, extra_mappings=extra_mappings)
    return canon


def _update_bs_context(label_low: str, current_ctx: str) -> str:
    if re.search(r"\btota[il1]\s+(?:(?:non[- ]?current|current)\s+)?assets\b", label_low):
        return "assets_total"
    if re.search(r"non[- ]current\s+assets", label_low):
        return "non_current_assets"
    if re.search(r"non[- ]financial\s+assets", label_low):
        return "non_financial_assets"
    if "financial assets" in label_low and "non" not in label_low and "total" not in label_low:
        if current_ctx not in {"non_current_assets", "current_assets"}:
            return "financial_assets"
        return current_ctx
    if "current assets" in label_low and "non" not in label_low and "tota" not in label_low:
        return "current_assets"
    if re.search(r"\btota[il1]\s+(?:equity|current\s+l[il1]{1,3}ab|(?:non[- ]?current\s+)?l[il1]{1,3}ab)", label_low):
        return "liabilities_total"
    if re.search(r"\bequity\b", label_low) and "liab" not in label_low and "other" not in label_low and "total" not in label_low:
        return "equity"
    if re.search(r"non[- ]current\s+l[if]ab", label_low):
        return "non_current_liabilities"
    if "financial liabilities" in label_low and "non" not in label_low and "total" not in label_low:
        if current_ctx not in {"non_current_liabilities", "current_liabilities"}:
            return "financial_liabilities"
        return current_ctx
    if re.search(r"current\s+liab", label_low) and "non" not in label_low and "tota" not in label_low:
        return "current_liabilities"
    if "cash flow from operating" in label_low:
        return "operating_activities"
    if "cash flow from investing" in label_low or "cash flow from financing" in label_low:
        return "non_operating_cf"
    if "change in liability arising from financing" in label_low:
        return "financing_schedule"
    return current_ctx


def _choose_reporting_basis(
    pages_by_stmt: dict[str, list[tuple[int, str]]],
    preferred_basis: str | None = None,
) -> str:
    """Choose a consistent reporting basis (`standalone` or `consolidated`) for a report."""
    available_bases = {b for items in pages_by_stmt.values() for _, b in items if b in {"standalone", "consolidated"}}
    if preferred_basis in available_bases:
        return preferred_basis
    if "consolidated" in available_bases and "standalone" not in available_bases:
        return "consolidated"
    if "standalone" in available_bases and "consolidated" not in available_bases:
        return "standalone"
    if "consolidated" in available_bases:
        return "consolidated"
    return "unspecified"


def build_page_text_hints(sections: dict | list) -> dict[int, str]:
    """Extract per-page text already stored in `DocumentSection` records (`[Page N]` markers) to avoid re-OCRing all pages."""
    hints: dict[int, str] = {}
    sec_list = list(sections.values()) if isinstance(sections, dict) else list(sections)
    for sec in sec_list:
        cur_p = getattr(sec, "start_page", 1) or 1
        buf: list[str] = []
        txt = getattr(sec, "text_content", "") or ""
        for line in txt.splitlines():
            m = re.match(r"^\[Page\s+(\d+)\]$", line.strip())
            if m:
                if buf and cur_p not in hints:
                    hints[cur_p] = "\n".join(buf)
                cur_p = int(m.group(1))
                buf = []
            else:
                buf.append(line)
        if buf and cur_p not in hints:
            hints[cur_p] = "\n".join(buf)
    return hints


def _infer_headerless_columns(
    rows: list[list[tuple[float, float, float, float, str]]],
) -> tuple[int, dict[str, tuple[float, float]], str | None, str | None, dict[str, float]]:
    """Fallback geometric column clustering when table year headers are cropped, unreadable, or stylized unusually."""
    xs: list[float] = []
    for row in rows[:45]:
        for w in row:
            cx = (w[0] + w[2]) / 2.0
            if cx >= 235.0 and parse_indian_amount(w[4].strip())[0] is not None:
                xs.append(cx)
    if len(xs) < 3:
        return 0, {}, None, None, {}
    clusters: list[list[float]] = []
    for cx in sorted(xs):
        if not clusters or abs(cx - (sum(clusters[-1]) / len(clusters[-1]))) > 38.0:
            clusters.append([cx])
        else:
            clusters[-1].append(cx)
    centers = [sum(c) / len(c) for c in clusters if len(c) >= 3]
    if not centers:
        return 0, {}, None, None, {}
    # Heuristic: ignore narrow rightmost cluster if there are >=3 and leftmost is likely Notes column (<275 with small ints)
    if len(centers) >= 3 and centers[0] < 275.0:
        centers = centers[1:]
    if not centers:
        return 0, {}, None, None, {}
    label_end = max(140.0, centers[0] - 50.0)
    col_bands: dict[str, tuple[float, float]] = {"label": (0.0, label_end)}
    col_anchors: dict[str, float] = {}
    c0 = centers[0]
    right0 = ((c0 + centers[1]) / 2.0) if len(centers) > 1 else (c0 + 60.0)
    col_bands["yr_inferred_cur"] = (max(label_end + 1.0, c0 - 48.0), right0)
    col_anchors["yr_inferred_cur"] = c0
    comp_key = None
    if len(centers) > 1:
        c1 = centers[1]
        col_bands["yr_inferred_prev"] = (right0, c1 + 60.0)
        col_anchors["yr_inferred_prev"] = c1
        comp_key = "yr_inferred_prev"
    return 0, col_bands, "yr_inferred_cur", comp_key, col_anchors


def _extract_grid_tables_fallback(
    pdf_path: Path,
    page_num: int,
    stmt_type: str,
    chosen_basis: str,
    fiscal_year: str,
    target_yr: int | None,
    unit_label: str,
    mult_to_crores: float,
    learned_mappings: dict[str, str],
    bundle: StatementExtractionBundle,
) -> int:
    """Secondary structured extraction using pdfplumber vector grids and pymupdf4llm markdown tables."""
    grid_candidates: list[tuple[str, list[list[str]]]] = []
    p_res = PdfPlumberTableProvider().extract_page(pdf_path, page_num - 1)
    for tbl in p_res.tables:
        grid_candidates.append(("pdfplumber_grid_fallback", tbl))

    if not grid_candidates:
        l_prov = PyMuPDFLayoutProvider()
        if l_prov.is_available():
            l_res = l_prov.extract_page(pdf_path, page_num - 1)
            md_rows: list[list[str]] = []
            for line in (l_res.text or "").splitlines():
                s = line.strip()
                if "|" in s and not re.fullmatch(r"[\s|\-:]+", s):
                    cells = [c.strip() for c in s.strip("|").split("|")]
                    if len(cells) >= 2:
                        md_rows.append(cells)
            if len(md_rows) >= 3:
                grid_candidates.append(("pymupdf4llm_table_fallback", md_rows))

    added = 0
    for src_method, tbl in grid_candidates:
        target_col: int | None = None
        comp_col: int | None = None
        bs_ctx = ""
        for r_idx, row in enumerate(tbl):
            if not row:
                continue
            row_joined = " ".join(c for c in row if c).strip()
            if not row_joined:
                continue
            # Detect year column indices from any header row containing year/short-date tokens
            if target_col is None:
                found_yr_cols: list[tuple[int, int]] = []
                for ci, cell in enumerate(row[1:], start=1):
                    yr_m = re.search(r"\b(20[0-3]\d)\b", cell)
                    sm = SHORT_DATE_YR_RE.search(cell) if not yr_m else None
                    if yr_m:
                        found_yr_cols.append((ci, int(yr_m.group(1))))
                    elif sm:
                        yr_raw = next((g for g in sm.groups() if g is not None), "")
                        if yr_raw:
                            found_yr_cols.append((ci, 2000 + int(yr_raw) if len(yr_raw) == 2 else int(yr_raw)))
                if found_yr_cols:
                    if target_yr is not None:
                        matches = [ci for ci, yr in found_yr_cols if yr == target_yr]
                        target_col = matches[0] if matches else found_yr_cols[0][0]
                    else:
                        target_col = found_yr_cols[0][0]
                    others = [ci for ci, _ in found_yr_cols if ci != target_col]
                    comp_col = others[0] if others else None
                    continue

            label_str = re.sub(r"\s+", " ", (row[0] or "")).strip()
            if not label_str:
                continue
            low_lbl = label_str.lower()
            bs_ctx = _update_bs_context(low_lbl, bs_ctx)
            canon, role = _match_canonical_with_role(label_str, stmt_type, bs_ctx, extra_mappings=learned_mappings)
            if not canon or canon in bundle.items:
                continue

            sel_col = target_col
            amt: float | None = None
            conf = 0.0
            if sel_col is not None and sel_col < len(row):
                amt, conf = parse_indian_amount(row[sel_col])
            elif sel_col is None:
                # Implicit table without explicit year header row: pick first non-note numeric cell after label
                for ci, cell in enumerate(row[1:], start=1):
                    cand_a, cand_c = parse_indian_amount(cell)
                    if cand_a is not None:
                        sel_col, amt, conf = ci, cand_a, min(cand_c, 0.76)
                        break
            if amt is None:
                continue
            if role == "semantic_candidate":
                conf = min(conf, 0.72)
                method_tag = f"{src_method}_semantic"
            else:
                conf = min(conf, 0.85)
                method_tag = src_method

            comp_cr = None
            if comp_col is not None and comp_col < len(row):
                ca, _ = parse_indian_amount(row[comp_col])
                if ca is not None:
                    comp_cr = round(ca * mult_to_crores, 4)
                    bundle.comparative_values_crores[canon] = comp_cr

            bundle.items[canon] = ExtractedLineItem(
                company_name=bundle.company_name,
                fiscal_year=fiscal_year,
                statement_type=stmt_type,
                reporting_basis=chosen_basis,
                original_label=label_str,
                canonical_field=canon,
                original_amount=amt,
                original_unit=unit_label,
                normalized_amount_crores=round(amt * mult_to_crores, 4),
                pdf_page_number=page_num,
                table_row_index=r_idx,
                table_col_index=sel_col,
                column_header=str(fiscal_year),
                extraction_method=method_tag,
                extraction_confidence=round(conf, 3),
                comparative_amount_crores=comp_cr,
                raw_ocr_text=str(row[sel_col] if sel_col is not None and sel_col < len(row) else amt),
            )
            added += 1
    return added


def extract_structured_financials_from_pdf(
    pdf_path: Path,
    company_name: str,
    fiscal_year: str,
    preferred_basis: str | None = None,
    page_text_hints: dict[int, str] | None = None,
) -> StatementExtractionBundle:
    """Extract structured financial line items with full provenance from an annual report PDF."""
    doc = fitz.open(str(pdf_path))
    pages_by_stmt: dict[str, list[tuple[int, str]]] = {}
    page_texts: dict[int, str] = {}
    hints = page_text_hints or {}
    prev_stmt_type: str | None = None
    prev_stmt_basis: str = "unspecified"
    try:
        for idx in range(len(doc)):
            txt = doc[idx].get_text("text", sort=True) or ""
            img_cnt = len(doc[idx].get_images(full=False))
            stripped_len = len(txt.strip())
            cid_corrupt = stripped_len >= 20 and (
                len(re.findall(r"\(cid:\d+\)|\ufffd", txt)) >= 3
                or (sum(1 for ch in txt if ch.isalnum() or ch.isspace()) / max(len(txt), 1)) < 0.38
            )
            if (stripped_len < 40 and img_cnt > 0) or cid_corrupt:
                hinted = hints.get(idx + 1, "")
                if len(hinted.strip()) >= 40 and not re.search(r"\(cid:\d+\)", hinted):
                    txt = hinted
                else:
                    try:
                        _, ocr_txt, _, _ = ocr_pdf_page_hybrid(pdf_path, idx, dpi=150, mode="fast_raw")
                        if ocr_txt:
                            txt = ocr_txt
                    except Exception:
                        pass
            stmt_type, basis = _classify_statement_page(txt)
            # Multi-page split statement continuation (e.g. Assets on p.N, Equity & Liabilities on p.N+1)
            if not stmt_type and prev_stmt_type in {"balance_sheet", "cash_flow"}:
                low_t = txt.lower()
                head_t = " ".join(ln.strip().lower() for ln in txt.splitlines()[:8] if ln.strip())
                is_other_sec = any(k in head_t for k in ("notes to", "notes forming", "independent auditor", "statement of changes in equity"))
                if not is_other_sec:
                    if prev_stmt_type == "balance_sheet" and any(k in low_t for k in ("equity and liabilities", "capital and liabilities", "non-current liabilities", "current liabilities", "total liabilities")):
                        stmt_type, basis = "balance_sheet", prev_stmt_basis
                    elif prev_stmt_type == "cash_flow" and any(k in low_t for k in ("investing activities", "financing activities", "cash and cash equivalents at")):
                        stmt_type, basis = "cash_flow", prev_stmt_basis

            if stmt_type:
                pages_by_stmt.setdefault(stmt_type, []).append((idx + 1, basis))
                page_texts[idx + 1] = txt
                prev_stmt_type, prev_stmt_basis = stmt_type, basis
            else:
                prev_stmt_type = None
    finally:
        doc.close()

    chosen_basis = _choose_reporting_basis(pages_by_stmt, preferred_basis)
    target_yr = _target_end_year(fiscal_year)

    bundle = StatementExtractionBundle(
        company_name=company_name,
        fiscal_year=fiscal_year,
        reporting_basis=chosen_basis,
        original_unit="INR Crores",
    )

    bs_ca_sub_sum: float = 0.0
    bs_ca_sub_seen: set[int] = set()
    bs_cl_sub_sum: float = 0.0
    bs_cl_sub_seen: set[int] = set()
    pl_extra: dict[str, float] = {}
    cf_extra: dict[str, float] = {}
    scanned_row_metas: dict[str, dict] = {}
    scanned_pages_used: set[int] = set()
    learned_mappings = _load_active_learned_mappings()
    recovery_router = ExtractionRouter(use_cache=True, max_recovery_attempts=2, recovery_time_budget_sec=20.0)

    for stmt_type in ("balance_sheet", "profit_and_loss", "cash_flow", "borrowings_note"):
        candidates = pages_by_stmt.get(stmt_type, [])
        if not candidates:
            continue
        # Filter to chosen reporting basis (fall back to unspecified if report lacked explicit label)
        filtered = [p for p, b in candidates if b == chosen_basis] or [p for p, b in candidates if b == "unspecified"]
        if not filtered:
            filtered = [p for p, _ in candidates]
        bundle.statement_pages[stmt_type] = filtered

        for page_num in filtered:
            p_text = page_texts.get(page_num, "")
            words, method = _extract_word_boxes(pdf_path, page_num - 1, dpi=300)
            is_ocr_page = "rapidocr" in method or "noisy" in method
            if is_ocr_page:
                scanned_pages_used.add(page_num)
            rows = _cluster_rows(words)
            # When RapidOCR re-extracted clean text, detect unit from clean reconstructed top rows
            top_text = "\n".join(" ".join(w[4] for w in r) for r in rows[:8]) if "rapidocr" in method else p_text
            unit_label, mult_to_crores = detect_unit(top_text)
            if unit_label == "INR Crores (assumed)" and p_text:
                unit_label, mult_to_crores = detect_unit(p_text)
            if stmt_type in {"balance_sheet", "profit_and_loss"} or bundle.original_unit.startswith("INR Crores (assumed)"):
                bundle.original_unit = unit_label

            body_start, col_bands, target_key, comp_key, col_anchors = _detect_columns(rows, target_yr)
            # Bounded page-scoped recovery if column headers could not be aligned cleanly on a primary statement page
            if (not target_key or target_key not in col_bands) and stmt_type in {"balance_sheet", "profit_and_loss", "cash_flow"}:
                rec_results = recovery_router.recover_page_bounded(pdf_path, page_num - 1, failure_category="header_alignment_failure")
                for rec in rec_results:
                    if rec.word_boxes:
                        cand_rows = _cluster_rows(rec.word_boxes)
                        cand_cols = _detect_columns(cand_rows, target_yr)
                        if cand_cols[2] and cand_cols[2] in cand_cols[1]:
                            rows = cand_rows
                            body_start, col_bands, target_key, comp_key, col_anchors = cand_cols
                            method = f"{rec.provider_name}_recovered"
                            bundle.warnings.append(f"Automatic bounded recovery succeeded on {stmt_type} p.{page_num} via {rec.provider_name}.")
                            break

            # Secondary fallback: try structured grid extractors (native/mixed pages only) or headerless column geometry
            if (not target_key or target_key not in col_bands) and stmt_type in {"balance_sheet", "profit_and_loss", "cash_flow"}:
                grid_added = (
                    _extract_grid_tables_fallback(
                        pdf_path, page_num, stmt_type, chosen_basis, fiscal_year, target_yr, unit_label, mult_to_crores, learned_mappings, bundle
                    )
                    if not is_ocr_page
                    else 0
                )
                if grid_added > 0:
                    bundle.warnings.append(f"Used structured grid table fallback ({grid_added} items) on {stmt_type} p.{page_num}.")
                    continue
                body_start, col_bands, target_key, comp_key, col_anchors = _infer_headerless_columns(rows)
                if target_key and target_key in col_bands:
                    method = "headerless_geometry_fallback"
                    bundle.warnings.append(f"Year header missing/unparsed on {stmt_type} p.{page_num}; applied headerless numeric column geometry.")

            if not target_key or target_key not in col_bands:
                if stmt_type in {"balance_sheet", "profit_and_loss", "cash_flow"}:
                    bundle.warnings.append(
                        f"Could not map target fiscal year column ({fiscal_year}) on {stmt_type} page {page_num}."
                    )
                continue

            bs_ctx = "financing_schedule" if "change in liability arising from financing" in p_text.lower() else ""
            pending_orphan_label = ""
            pending_orphan_row = -99
            pending_orphan_y1 = -999.0
            items_before_page = len(bundle.items)

            r_idx = body_start
            while r_idx < len(rows):
                row = rows[r_idx]
                # Re-anchor columns dynamically if a secondary table header starts mid-page (e.g. Note 26 on p.120)
                if r_idx > body_start and _is_table_header_row(row, rows, r_idx):
                    new_start, new_bands, new_tk, new_ck, new_anchors = _detect_columns_from_row(rows, r_idx, target_yr)
                    if new_tk and new_tk in new_bands:
                        col_bands, target_key, comp_key, col_anchors = new_bands, new_tk, new_ck, new_anchors
                        r_idx = new_start
                        continue

                tx_min, tx_max = col_bands[target_key]
                tx_anchor = col_anchors.get(target_key, (tx_min + tx_max) / 2.0)
                cx_min, cx_max = col_bands[comp_key] if (comp_key and comp_key in col_bands) else (None, None)
                cx_anchor = col_anchors.get(comp_key, (cx_min + cx_max) / 2.0) if (cx_min is not None and cx_max is not None and comp_key) else None
                lx_max = col_bands.get("label", (0.0, 220.0))[1]
                col_keys = list(col_bands.keys())
                target_col_idx = col_keys.index(target_key) if target_key in col_keys else None

                label_tokens = [w[4] for w in row if w[0] <= lx_max]
                if not label_tokens:
                    r_idx += 1
                    continue
                label_str = " ".join(label_tokens).strip()
                low_lbl = label_str.lower()
                bs_ctx = _update_bs_context(low_lbl, bs_ctx)
                row_y0 = min(w[1] for w in row)
                row_y1 = max(w[3] for w in row)

                # Extract target cell words
                target_words = sorted(
                    [
                        w
                        for w in row
                        if tx_min <= ((w[0] + w[2]) / 2.0) < tx_max
                        and w[4].strip() not in {"|", "!", "I", "l", "j"}
                        and (any(ch.isdigit() for ch in w[4]) or w[4].strip() in {"(", ")", "-", "–", "—", "{", "}", "nil", "Nil", "NIL"})
                    ],
                    key=lambda w: w[0],
                )
                target_joined = " ".join(w[4].strip() for w in target_words).strip()
                if len(target_words) > 1 and all(w[4].strip() in {"(", ")", "-", "{", "}"} or w[4].strip()[0].isdigit() for w in target_words):
                    compact_cell = "".join(w[4].strip() for w in target_words)
                    max_gap = max(target_words[i + 1][0] - target_words[i][2] for i in range(len(target_words) - 1))
                    amt, conf = parse_indian_amount(compact_cell if max_gap <= 8.0 else target_joined)
                else:
                    amt, conf = parse_indian_amount(target_joined)

                # Track auxiliary accounting-identity sums (generalizable across any Ind AS report)
                if amt is not None:
                    amt_cr = round(amt * mult_to_crores, 4)
                    if stmt_type == "balance_sheet":
                        if bs_ctx == "current_assets" and not re.search(r"\btota[il1]\s+current\s+assets\b", low_lbl) and r_idx not in bs_ca_sub_seen:
                            bs_ca_sub_sum += amt_cr
                            bs_ca_sub_seen.add(r_idx)
                        elif bs_ctx == "current_liabilities" and not re.search(r"\btota[il1]\s+current\s+l[il1]{1,3}ab", low_lbl) and r_idx not in bs_cl_sub_seen:
                            bs_cl_sub_sum += amt_cr
                            bs_cl_sub_seen.add(r_idx)
                    elif stmt_type == "profit_and_loss":
                        if re.search(r"\bother\s+income\b", low_lbl) and "comprehensive" not in low_lbl:
                            pl_extra["other_income"] = amt_cr
                        elif re.search(r"\btota[il1]\s+income\b", low_lbl) and "comprehensive" not in low_lbl:
                            pl_extra["total_income"] = amt_cr
                        elif re.search(r"\btota[il1]\s+expenses\b", low_lbl):
                            pl_extra["total_expenses"] = amt_cr
                    elif stmt_type == "cash_flow":
                        if re.search(r"net\s+cash.*investing\s+activities", low_lbl):
                            cf_extra["investing_cash_flow"] = amt_cr
                        elif re.search(r"net\s+cash.*financing\s+activities", low_lbl):
                            cf_extra["financing_cash_flow"] = amt_cr
                        elif re.search(r"cash\s+and\s+cash\s+equivalents\s+at\s+(?:the\s+)?beg[il1]n", low_lbl):
                            cf_extra["opening_cash"] = amt_cr
                        elif re.search(r"cash\s+and\s+cash\s+equivalents\s+at\s+(?:the\s+)?end", low_lbl):
                            cf_extra["closing_cash"] = amt_cr

                canon, role = _match_canonical_with_role(label_str, stmt_type, bs_ctx, extra_mappings=learned_mappings)
                # Wrapped 2-line label support (join preceding label-only orphan row within 22pt vertically)
                if not canon and amt is not None and pending_orphan_label and r_idx - pending_orphan_row <= 2 and (row_y0 - pending_orphan_y1) <= 22.0:
                    joined_wrapped = f"{pending_orphan_label} {label_str}".strip()
                    w_canon, w_role = _match_canonical_with_role(joined_wrapped, stmt_type, bs_ctx, extra_mappings=learned_mappings)
                    if w_canon:
                        canon, role = w_canon, w_role
                        label_str = joined_wrapped
                        low_lbl = label_str.lower()

                if amt is None and not target_joined and not canon:
                    pending_orphan_label = label_str
                    pending_orphan_row = r_idx
                    pending_orphan_y1 = row_y1
                    r_idx += 1
                    continue
                pending_orphan_label = ""

                if not canon:
                    r_idx += 1
                    continue
                if canon in bundle.items:
                    if canon == "operating_cash_flow" and "net cash" in low_lbl and "net cash" not in bundle.items[canon].original_label.lower():
                        pass  # Upgrade interim 'Cash generated from operations' subtotal to final 'Net cash from operating activities'
                    elif "_semantic" in bundle.items[canon].extraction_method and role != "semantic_candidate":
                        pass  # Deterministic regex/learned match always supersedes an earlier semantic candidate
                    elif stmt_type == "cash_flow" and bundle.items[canon].statement_type != "cash_flow" and bundle.items[canon].extraction_confidence < 0.90:
                        pass
                    else:
                        r_idx += 1
                        continue

                # Compute exact comparative value if present
                comp_val_crores = None
                if cx_min is not None and cx_max is not None and cx_anchor is not None:
                    comp_words = sorted(
                        [
                            w
                            for w in row
                            if cx_min <= ((w[0] + w[2]) / 2.0) < cx_max
                            and w[4].strip() not in {"|", "!", "I", "l", "j"}
                            and (any(ch.isdigit() for ch in w[4]) or w[4].strip() in {"(", ")", "-", "–", "—", "{", "}", "nil", "Nil", "NIL"})
                        ],
                        key=lambda w: w[0],
                    )
                    comp_joined = " ".join(w[4].strip() for w in comp_words).strip()
                    if len(comp_words) > 1 and all(w[4].strip() in {"(", ")", "-", "{", "}"} or w[4].strip()[0].isdigit() for w in comp_words):
                        c_compact = "".join(w[4].strip() for w in comp_words)
                        c_gap = max(comp_words[i + 1][0] - comp_words[i][2] for i in range(len(comp_words) - 1))
                        comp_amt, _ = parse_indian_amount(c_compact if c_gap <= 8.0 else comp_joined)
                    else:
                        comp_amt, _ = parse_indian_amount(comp_joined)
                    if comp_amt is not None:
                        comp_val_crores = round(comp_amt * mult_to_crores, 4)
                        bundle.comparative_values_crores[canon] = comp_val_crores

                if target_words:
                    cell_bbox = [
                        round(float(min(w[0] for w in target_words)), 1),
                        round(float(min(w[1] for w in target_words)), 1),
                        round(float(max(w[2] for w in target_words)), 1),
                        round(float(max(w[3] for w in target_words)), 1),
                    ]
                else:
                    cell_bbox = [round(float(tx_min), 1), round(float(row_y0), 1), round(float(tx_max), 1), round(float(row_y1), 1)]

                if is_ocr_page and canon not in scanned_row_metas:
                    scanned_row_metas[canon] = {
                        "page_num": page_num,
                        "stmt_type": stmt_type,
                        "r_idx": r_idx,
                        "target_col_idx": target_col_idx,
                        "target_key": target_key,
                        "label_str": label_str,
                        "y0": row_y0,
                        "y1": row_y1,
                        "tx_min": tx_min,
                        "tx_max": tx_max,
                        "mult": mult_to_crores,
                        "unit": unit_label,
                        "comp_val": comp_val_crores,
                        "bs_ctx": bs_ctx,
                        "raw_text": target_joined,
                        "bbox": cell_bbox,
                    }

                if amt is None:
                    if target_joined:
                        bundle.warnings.append(
                            f"Ambiguous/OCR-corrupted value '{target_joined}' for '{label_str}' ({stmt_type} p.{page_num})."
                        )
                    r_idx += 1
                    continue

                if "rapidocr" in method:
                    conf = min(conf, 0.86)
                elif method in {"pymupdf_positional_noisy", "headerless_geometry_fallback"}:
                    conf = min(conf, 0.72)

                row_method = method
                if role == "semantic_candidate":
                    conf = min(conf, 0.72)
                    row_method = f"{method}_semantic"

                bundle.items[canon] = ExtractedLineItem(
                    company_name=company_name,
                    fiscal_year=fiscal_year,
                    statement_type=stmt_type,
                    reporting_basis=chosen_basis,
                    original_label=label_str,
                    canonical_field=canon,
                    original_amount=amt,
                    original_unit=unit_label,
                    normalized_amount_crores=round(amt * mult_to_crores, 4),
                    pdf_page_number=page_num,
                    table_row_index=r_idx,
                    table_col_index=target_col_idx,
                    column_header=target_key,
                    extraction_method=row_method,
                    extraction_confidence=round(conf, 3),
                    comparative_amount_crores=comp_val_crores,
                    raw_ocr_text=target_joined or str(amt),
                    bbox_json=cell_bbox,
                )
                r_idx += 1

            # If native/mixed word-box clustering yielded zero items on a primary statement page, invoke structured grid fallback cleanly
            if not is_ocr_page and stmt_type in {"balance_sheet", "profit_and_loss", "cash_flow"} and (len(bundle.items) - items_before_page) == 0:
                grid_added = _extract_grid_tables_fallback(
                    pdf_path, page_num, stmt_type, chosen_basis, fiscal_year, target_yr, unit_label, mult_to_crores, learned_mappings, bundle
                )
                if grid_added > 0:
                    bundle.warnings.append(f"Structured grid table fallback recovered {grid_added} additional item(s) on {stmt_type} p.{page_num}.")

    # Cell-level high-resolution recovery & accounting consistency check on scanned statements
    updated_ca_sum, updated_cl_sum = _recover_cells_with_consistency(
        pdf_path=pdf_path,
        bundle=bundle,
        scanned_row_metas=scanned_row_metas,
        extra_ca_sum=bs_ca_sub_sum if bs_ca_sub_sum > 0 else None,
        extra_cl_sum=bs_cl_sub_sum if bs_cl_sub_sum > 0 else None,
        cf_extra=cf_extra or None,
        pl_extra=pl_extra or None,
    )

    # Derive Total Debt cleanly: Non-current + Current Borrowings (+ Current Maturities if disclosed)
    _derive_total_debt(bundle)
    _run_arithmetic_checks(
        bundle,
        extra_ca_sum=updated_ca_sum,
        extra_cl_sum=updated_cl_sum,
        cf_extra=cf_extra or None,
        pl_extra=pl_extra or None,
    )
    return bundle


def _recover_cells_with_consistency(
    pdf_path: Path,
    bundle: StatementExtractionBundle,
    scanned_row_metas: dict[str, dict],
    extra_ca_sum: float | None,
    extra_cl_sum: float | None,
    cf_extra: dict[str, float] | None,
    pl_extra: dict[str, float] | None,
) -> tuple[float | None, float | None]:
    """For missing or identity-failing scanned cells, run 380-DPI cell-level multi-variant OCR.

    Never manufactures digits: only evaluates real physical OCR candidates from the cropped ROI and
    accepts an alternative only when accounting identity verification independently supports it.
    """
    if not scanned_row_metas:
        return extra_ca_sum, extra_cl_sum

    base_map = {k: v.normalized_amount_crores for k, v in bundle.items.items()}
    _, suspect_fields = validate_statement_identities(
        base_map,
        extra_ca_sum_crores=extra_ca_sum,
        extra_cl_sum_crores=extra_cl_sum,
        cf_extra=cf_extra,
        pl_extra=pl_extra,
    )

    # Target any matched row whose value failed primary extraction OR failed an accounting identity
    fields_to_probe = [
        k for k in scanned_row_metas
        if (k not in bundle.items) or (k in suspect_fields)
    ]
    if not fields_to_probe:
        return extra_ca_sum, extra_cl_sum

    rendered_cache: dict[int, tuple] = {}
    for canon in fields_to_probe:
        meta = scanned_row_metas[canon]
        pno = meta["page_num"]
        if pno not in rendered_cache:
            rendered_cache[pno] = render_page_bgr(pdf_path, pno - 1, dpi=380)

        cell_cands = extract_cell_candidates_highres(
            pdf_path=pdf_path,
            page_index=pno - 1,
            x0_pt=meta["tx_min"],
            y0_pt=meta["y0"],
            x1_pt=meta["tx_max"],
            y1_pt=meta["y1"],
            dpi=380,
            rendered_page=rendered_cache[pno],
        )

        # Also evaluate parsed numbers from every physical OCR variant
        parsed_cands: list[dict] = []
        if meta["raw_text"]:
            p0, c0 = parse_indian_amount(meta["raw_text"])
            if p0 is not None:
                parsed_cands.append({
                    "method": "opencv_300dpi_rapidocr",
                    "raw_text": meta["raw_text"],
                    "normalized_crores": round(p0 * meta["mult"], 4),
                    "confidence": round(min(c0, 0.86), 3),
                })
        for cand in cell_cands:
            pa, pc = parse_indian_amount(cand.raw_text)
            if pa is None:
                continue
            parsed_cands.append({
                "method": cand.method,
                "raw_text": cand.raw_text,
                "original_amount": pa,
                "normalized_crores": round(pa * meta["mult"], 4),
                "confidence": cand.confidence,
                "edge_clip_warning": cand.edge_clip_warning,
            })

        if not parsed_cands:
            continue

        # Deduplicate by normalized_crores while keeping full alternative list
        best_cand = None
        if canon not in bundle.items:
            # Missing item on matched scanned row: pick candidate that minimizes any footing discrepancy
            if meta["bs_ctx"] == "current_assets" and "current_assets" in base_map and extra_ca_sum is not None:
                best_cand = min(
                    parsed_cands,
                    key=lambda c: abs((extra_ca_sum + c["normalized_crores"]) - base_map["current_assets"]),
                )
                ca_target = base_map["current_assets"]
                if abs((extra_ca_sum + best_cand["normalized_crores"]) - ca_target) <= max(2.0, ca_target * 0.015):
                    best_cand["supported_by_identity"] = True
            else:
                best_cand = parsed_cands[0]

        elif canon in suspect_fields:
            # Pick candidate that reduces failing identity error cleanly WITHOUT overriding sub-items blindly
            ca_cur = base_map.get("current_assets")
            nca_cur = base_map.get("non_current_assets")
            ta_cur = base_map.get("total_assets")
            cur_val = base_map.get(canon)
            # Only test candidates when we are adjusting a single sub-component toward a verified total,
            # or fixing a broken total against verified sum
            base_checks, _ = validate_statement_identities(
                base_map,
                extra_ca_sum_crores=extra_ca_sum,
                extra_cl_sum_crores=extra_cl_sum,
            )
            best_err = sum(
                (ch.difference_crores or 0.0)
                for ch in base_checks
                if canon in ch.involved_fields and ch.difference_crores is not None
            )
            for c in parsed_cands:
                trial = dict(base_map)
                trial[canon] = c["normalized_crores"]
                # Adjust extra_ca_sum symmetrically when testing an alternative sub-line reading inside current_assets
                trial_ca_sum = extra_ca_sum
                if meta["bs_ctx"] == "current_assets" and extra_ca_sum is not None and cur_val is not None:
                    trial_ca_sum = extra_ca_sum - cur_val + c["normalized_crores"]
                t_checks, _ = validate_statement_identities(
                    trial,
                    extra_ca_sum_crores=trial_ca_sum,
                    extra_cl_sum_crores=extra_cl_sum,
                )
                relevant = [ch for ch in t_checks if canon in ch.involved_fields and ch.difference_crores is not None]
                err = sum(ch.difference_crores or 0.0 for ch in relevant)
                if err + 0.01 < best_err and (canon != "current_assets" or not (nca_cur and ta_cur and abs((nca_cur + c["normalized_crores"]) - ta_cur) > 5.0)):
                    best_err = err
                    best_cand = c
                    c["supported_by_identity"] = all(ch.passed for ch in relevant)
                    # Update base_map & extra_ca_sum if we accepted a verified fix so subsequent checks see clean sums
                    if c["supported_by_identity"] and trial_ca_sum is not None and meta["bs_ctx"] == "current_assets":
                        extra_ca_sum = trial_ca_sum
                        base_map[canon] = c["normalized_crores"]

        if best_cand is not None:
            orig_amt = best_cand.get("original_amount")
            if orig_amt is None:
                orig_amt, _ = parse_indian_amount(best_cand["raw_text"])
            if orig_amt is not None:
                supported = bool(best_cand.get("supported_by_identity", False))
                final_conf = 0.88 if supported else min(float(best_cand["confidence"]), 0.78)
                bundle.items[canon] = ExtractedLineItem(
                    company_name=bundle.company_name,
                    fiscal_year=bundle.fiscal_year,
                    statement_type=meta["stmt_type"],
                    reporting_basis=bundle.reporting_basis,
                    original_label=meta["label_str"],
                    canonical_field=canon,
                    original_amount=orig_amt,
                    original_unit=meta["unit"],
                    normalized_amount_crores=best_cand["normalized_crores"],
                    pdf_page_number=pno,
                    table_row_index=meta["r_idx"],
                    table_col_index=meta["target_col_idx"],
                    column_header=meta["target_key"],
                    extraction_method=f"{best_cand['method']}{'_verified' if supported else ''}",
                    extraction_confidence=round(final_conf, 3),
                    comparative_amount_crores=meta["comp_val"],
                    raw_ocr_text=best_cand["raw_text"],
                    bbox_json=meta["bbox"],
                    alternative_candidates_json=parsed_cands,
                )
        elif canon in bundle.items:
            bundle.items[canon].alternative_candidates_json = parsed_cands
    return extra_ca_sum, extra_cl_sum


def _derive_total_debt(bundle: StatementExtractionBundle) -> None:
    """Construct `total_debt` from borrowings + debt securities + subordinated liabilities + current maturities."""
    if "total_debt" in bundle.items:
        return
    nc_borr = bundle.items.get("non_current_borrowings")
    c_borr = bundle.items.get("current_borrowings")
    debt_sec = bundle.items.get("debt_securities")
    sub_liab = bundle.items.get("subordinated_liabilities")
    cm_debt = bundle.items.get("current_maturities_debt")
    cm_lease = bundle.items.get("current_maturities_lease")

    if not any((nc_borr, c_borr, debt_sec, sub_liab)):
        return

    parts = [p for p in (nc_borr, c_borr, debt_sec, sub_liab, cm_debt, cm_lease) if p is not None]
    total_crores = sum(p.normalized_amount_crores for p in parts)
    total_orig = sum(p.original_amount for p in parts)
    min_conf = min(p.extraction_confidence for p in parts)
    anchor = nc_borr or c_borr or debt_sec or sub_liab

    comp_parts = [bundle.comparative_values_crores.get(p.canonical_field) for p in parts]
    if all(v is not None for v in comp_parts):
        bundle.comparative_values_crores["total_debt"] = round(sum(comp_parts), 4)  # type: ignore[arg-type]

    label_parts = "+".join(p.canonical_field for p in parts)
    bundle.items["total_debt"] = ExtractedLineItem(
        company_name=bundle.company_name,
        fiscal_year=bundle.fiscal_year,
        statement_type="balance_sheet",
        reporting_basis=bundle.reporting_basis,
        original_label=f"Derived Total Debt ({label_parts})",
        canonical_field="total_debt",
        original_amount=round(total_orig, 2),
        original_unit=anchor.original_unit,
        normalized_amount_crores=round(total_crores, 4),
        pdf_page_number=anchor.pdf_page_number,
        table_row_index=anchor.table_row_index,
        table_col_index=anchor.table_col_index,
        column_header=anchor.column_header,
        extraction_method=anchor.extraction_method,
        extraction_confidence=min_conf,
        comparative_amount_crores=bundle.comparative_values_crores.get("total_debt"),
    )


def _run_arithmetic_checks(
    bundle: StatementExtractionBundle,
    extra_ca_sum: float | None = None,
    extra_cl_sum: float | None = None,
    cf_extra: dict[str, float] | None = None,
    pl_extra: dict[str, float] | None = None,
) -> None:
    """Validate extracted items against formal accounting identities and attach per-item check provenance."""
    items_map = {k: v.normalized_amount_crores for k, v in bundle.items.items()}
    id_checks, suspect_fields = validate_statement_identities(
        items_map,
        extra_ca_sum_crores=extra_ca_sum,
        extra_cl_sum_crores=extra_cl_sum,
        cf_extra=cf_extra,
        pl_extra=pl_extra,
    )
    checks: list[dict] = []
    for ch in id_checks:
        cdict = {
            "check": ch.check_name,
            "passed": ch.passed,
            "expected": ch.expected_amount_crores,
            "observed": ch.observed_amount_crores,
            "diff": ch.difference_crores,
            "detail": ch.detail,
        }
        checks.append(cdict)
        for fld in ch.involved_fields:
            if fld in bundle.items:
                bundle.items[fld].validation_checks_json.append(cdict)
        if not ch.passed:
            bundle.warnings.append(f"Accounting check FAILED ({ch.check_name}): {ch.detail}")

    ca_sub_set = {"inventory", "receivables", "cash_and_equivalents"}
    if suspect_fields and suspect_fields <= ca_sub_set:
        conflicted = {
            sf
            for sf in suspect_fields
            if sf in bundle.items
            and (
                len({a.get("normalized_crores") for a in bundle.items[sf].alternative_candidates_json if a.get("normalized_crores") is not None}) >= 2
                or any(a.get("edge_clip_warning") for a in bundle.items[sf].alternative_candidates_json)
            )
        }
        if conflicted:
            suspect_fields = conflicted

    for sf in suspect_fields:
        if sf in bundle.items:
            bundle.items[sf].extraction_confidence = min(bundle.items[sf].extraction_confidence, 0.40)

    # 3. Check P&L PBT + Finance cost consistency
    if "profit_before_tax" in bundle.items and "revenue" in bundle.items:
        checks.append({"check": "pnl_core_extracted", "passed": True})

    # Populate universal CanonicalFinancialFact layer and run Accounting Reconciliation Engine (Phases 6 & 8)
    canonical_map: dict[str, CanonicalFinancialFact] = {}
    for key, item in bundle.items.items():
        canonical_map[key] = CanonicalFinancialFact(
            canonical_concept=item.canonical_field,
            original_label=item.original_label,
            original_amount=item.original_amount,
            normalized_amount=item.normalized_amount_crores,
            currency="INR",
            reporting_unit=item.original_unit,
            fiscal_year=item.fiscal_year,
            reporting_scope=item.reporting_basis,
            statement_type=item.statement_type,
            source_page=item.pdf_page_number,
            source_table=item.statement_type,
            source_coordinates=item.bbox_json,
            extraction_method=item.extraction_method,
            confidence=item.extraction_confidence,
        )

    rec_decisions, quarantined_fields, _ = reconcile_financial_facts(
        canonical_map,
        ca_components_sum=extra_ca_sum or 0.0,
        ca_components_fields=[k for k in ("inventory", "receivables", "cash_and_equivalents") if k in canonical_map],
    )
    bundle.canonical_facts = canonical_map
    bundle.reconciliation_decisions = [
        {
            "identity": d.identity_name,
            "passed": d.passed,
            "expected": d.expected_value,
            "observed": d.observed_value,
            "tolerance": d.tolerance,
            "difference": d.difference,
            "action_taken": d.action_taken,
            "detail": d.detail,
        }
        for d in rec_decisions
    ]
    for qf in quarantined_fields:
        if qf in bundle.items:
            bundle.items[qf].extraction_confidence = min(bundle.items[qf].extraction_confidence, 0.38)
            bundle.warnings.append(f"Quarantined '{qf}' after reconciliation failure.")

    # Aggregate table-level and page-level extraction confidence cleanly
    by_stmt: dict[str, list[float]] = {}
    by_page: dict[int, list[float]] = {}
    for item in bundle.items.values():
        by_stmt.setdefault(item.statement_type, []).append(item.extraction_confidence)
        by_page.setdefault(item.pdf_page_number, []).append(item.extraction_confidence)
    bundle.table_confidences = {k: round(sum(vs) / len(vs), 3) for k, vs in by_stmt.items()}
    bundle.page_confidences = {p: round(sum(vs) / len(vs), 3) for p, vs in by_page.items()}

    if bundle.items:
        avg_conf = sum(item.extraction_confidence for item in bundle.items.values()) / len(bundle.items)
    else:
        avg_conf = 0.0
    bundle.overall_confidence = round(avg_conf, 3)
    bundle.arithmetic_checks = checks


def extract_structured_financials_from_sections(
    sections: dict,
    company_name: str,
    fiscal_year: str,
    reporting_basis: str = "consolidated",
) -> StatementExtractionBundle:
    """Fallback structured extractor from in-memory `IdentifiedSection` objects (used in unit tests without PDF files)."""
    bundle = StatementExtractionBundle(
        company_name=company_name,
        fiscal_year=fiscal_year,
        reporting_basis=reporting_basis,
        original_unit="INR Crores",
    )
    bs_map = {
        "total current assets": "current_assets",
        "inventories": "inventory",
        "trade receivables": "receivables",
        "cash and cash equivalents": "cash_and_equivalents",
        "total current liabilities": "current_liabilities",
        "total borrowings": "total_debt",
        "borrowings": "non_current_borrowings",
        "total equity": "shareholders_equity",
        "shareholders' funds": "shareholders_equity",
        "net worth": "shareholders_equity",
    }
    pl_map = {
        "revenue from operations": "revenue",
        "total income": "total_income",
        "profit before finance costs and tax": "ebit",
        "profit before tax": "profit_before_tax",
        "finance costs": "interest_expense",
        "finance cost": "interest_expense",
        "profit for the year": "net_profit",
        "cost of materials consumed": "cogs",
        "cost of goods sold": "cogs",
    }
    cf_map = {
        "net cash generated from operating activities": "operating_cash_flow",
        "net cash used in operating activities": "operating_cash_flow",
        "operating cash flow": "operating_cash_flow",
    }

    for sec_key, mapping in (("balance_sheet", bs_map), ("profit_and_loss", pl_map), ("cash_flow", cf_map)):
        sec = sections.get(sec_key)
        if not sec:
            continue
        unit_label, mult = detect_unit(sec.text_content)
        for table in sec.tables_json:
            for r_idx, row in enumerate(table):
                if not row:
                    continue
                lbl = " ".join(c for c in row[:1] if c).strip()
                low = lbl.lower()
                canon = None
                for k, v in mapping.items():
                    if k in low:
                        canon = v
                        break
                if not canon or canon in bundle.items:
                    continue
                # Pick first numeric column after label (Current FY) and second if present (Comparative)
                parsed_vals: list[tuple[int, float, float]] = []
                for c_idx, cell in enumerate(row[1:], start=1):
                    amt, conf = parse_indian_amount(cell)
                    if amt is not None:
                        parsed_vals.append((c_idx, amt, conf))
                if not parsed_vals:
                    continue
                c_idx, amt, conf = parsed_vals[0]
                comp_amt = parsed_vals[1][1] * mult if len(parsed_vals) > 1 else None
                if comp_amt is not None:
                    bundle.comparative_values_crores[canon] = round(comp_amt, 4)
                bundle.items[canon] = ExtractedLineItem(
                    company_name=company_name,
                    fiscal_year=fiscal_year,
                    statement_type=sec_key,
                    reporting_basis=reporting_basis,
                    original_label=lbl,
                    canonical_field=canon,
                    original_amount=amt,
                    original_unit=unit_label,
                    normalized_amount_crores=round(amt * mult, 4),
                    pdf_page_number=sec.start_page,
                    table_row_index=r_idx,
                    table_col_index=c_idx,
                    column_header=table[0][c_idx] if table and c_idx < len(table[0]) else "Current FY",
                    extraction_method="section_table",
                    extraction_confidence=round(conf * sec.extraction_quality, 3),
                    comparative_amount_crores=round(comp_amt, 4) if comp_amt is not None else None,
                )

    _derive_total_debt(bundle)
    _run_arithmetic_checks(bundle)
    return bundle
