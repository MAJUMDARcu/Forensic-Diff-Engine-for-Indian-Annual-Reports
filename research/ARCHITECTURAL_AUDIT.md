# Phase 1: Complete Architectural Audit & Baseline Report

**Audit Date:** 2026-12-10  
**Repository Baseline:** `37 / 37` automated pytest tests passing (`189.85s`), Frontend Vite TypeScript bundle green, Database pre-refactor backup created at `data/backups/forensic_diff_pre_v5_backup.sqlite`.

---

## 1. Existing Architecture & Observed Failure Patterns

An inspection across all backend services, ORM models, API endpoints, ML pipelines, and frontend components revealed **nine systemic architectural bottlenecks** that force repeated Python edits when onboarding previously unseen Indian corporate annual reports:

1. **Hardcoded Financial Label Logic Inside Python (`financial_extractor.py:434-520`):**
   - `_match_canonical_field()` embeds regex rules directly inside Python `if/elif` chains. Adding a new Ind AS Schedule III Division III line item (e.g., NBFC `"Debt securities"`, `"Borrowings (other than debt securities)"`, `"Subordinated liabilities"`) or sector-specific revenue synonym requires modifying Python code rather than updating a versioned ontology configuration.
2. **Rigid Table Header Discovery (`financial_extractor.py:343-355`):**
   - `_is_table_header_row()` checks only `"particulars"` or plural `"notes"`/`"nates"`, causing real Schedule III Indian annual reports (including IL&FS Report `#26 p.109`: `Note | As at March 31, 2019 | As at March 31, 2018 | As at April 01, 2017` without `"Particulars"`) to return `target=None, comp=None` even when 100% of row text and numbers were cleanly OCR'd (`task-1506`).
3. **Single-Monolithic Extraction Flow Without Provider Interface or Bounded Recovery:**
   - PDF extraction mixes PyMuPDF, `pdfplumber`, and RapidOCR directly inside `pdf_extractor.py` and `financial_extractor.py` without a uniform `ExtractionProvider` abstraction, installed layout-aware `pymupdf4llm` integration, content-addressed page caching, or confidence-triggered bounded retry loops (`CLAHE` / `adaptive_bin` / layout fallback).
4. **No Canonical Financial Fact Schema Separated from Layout:**
   - Line items pass loosely between dicts, `ExtractedLineItem`, and ratio calculations, lacking explicit `validation_status` (`verified | candidate | quarantined | failed | unverified`) and structured reconciliation audit trails.
5. **Hardcoded Sector Dictionary & Partial Coverage (`sector_profiles.py`):**
   - Sector thresholds and applicability rules are stored as an immutable Python dict covering 12 keys, missing distinct profiles for `housing_finance`, `core_investment_company`, `conglomerates`, and separated `energy` vs `utilities`, and preventing configuration-only updates without touching Python.
6. **Zero-Imputed Machine Learning Anomaly Scoring (`financial_analyzer.py:57-84, 579`):**
   - `compute_isolation_forest_anomaly()` fits `IsolationForest` on a hardcoded 8-sample unscaled baseline array (`_HEALTHY_YOY_BASELINE`) across heterogeneous units (`Operating Cash Flow` in Crores alongside `Net Profit Margin` ratios) and replaces missing/N.A. ratios with `0.0` before scoring.
7. **Synchronous Comparison Endpoint Blocking Under Heavy Scans (`routes.py:807-869`):**
   - `/api/v1/reports/upload-async` supports background jobs, whereas `/api/v1/analyses/compare` runs synchronously without job tracking, checkpointing, progress updates, or cancellation.
8. **No Persistent Adaptive Knowledge Registry or Live HITL Recalculation:**
   - Analyst line-item overrides (`PATCH /line-items/{id}/correct`) saved notes on a single analysis run without learning reusable terminology/unit/layout mappings or recalculating downstream ratios and warning scores.
9. **Limited Real-World Multi-Company Archive:**
   - Only Jet Airways (`#23/#24`, `FY 2017-18` vs `FY 2018-19`) and IL&FS (`#25/#26`, `FY 2017-18` vs `FY 2018-19`) authentic reports exist locally on disk alongside synthetic demo PDFs; raw authentic reports for DHFL, Reliance Capital, TCS, SBI, HDFC Bank, etc. are not yet stored in `data/`.

---

## 2. Installed Environment & Optional Dependency Inventory

| Dependency | Version / Status in `.venv` | Architectural Role |
|---|---|---|
| `pymupdf` / `pymupdf_layout` / `pymupdf4llm` | Installed (`2.2` / `2.2`) | Native text, positional word boxes, & layout-aware Markdown/table extraction |
| `pdfplumber` | Installed (`0.11.11`) | Coordinate & vector-border table reconstruction |
| `opencv-python-headless` | Installed (`5.1.0.95`) | Deskewing, CLAHE contrast enhancement, adaptive thresholding, table boundary detection |
| `rapidocr` | Installed (`3.10.1`) | Offline PP-OCRv6 ONNX page & padded cell-level OCR |
| `pytesseract` / `tesseract` binary | Wrapper `0.3.13` (binary checked dynamically) | Optional secondary OCR fallback |
| `scikit-learn` / `sentence-transformers` | Installed (`1.9.1` / `6.3.0`) | TF-IDF semantic comparison & audited Isolation Forest (`StandardScaler`) |
| `docling` / `paddleocr` / Cloud AI APIs | **Not installed** | Registered via pluggable provider adapters; disabled cleanly without blocking baseline execution |

---

## 3. Baseline Performance Metrics (Pre-v5 Refactor)

| Metric | Measured Pre-v5 Value | Source |
|---|---|---|
| Backend Pytest Regression Suite | **37 passed, 0 failed** (`189.85s`) | `pytest backend/tests -v` |
| Frontend Build (`tsc -b && vite build`) | **Passed (`exit code 0`)** | `npm run build` |
| Jet Airways (`#23` vs `#24`) Ratio Coverage / Accuracy | `83.3%` coverage / `10/10` (`100%`) verified ratios | `Run #21` & `#24` |
| IL&FS (`#25` vs `#26`) Ratio Coverage / Latency | `25.0%` coverage (`72.31s` via Vite proxy) | `Run #28` |
| Auditor / Policy Held-Out F1 | `92.31% F1` (Auditor), `92.31% F1` (Policy) | `test_capability_validation.py` |
