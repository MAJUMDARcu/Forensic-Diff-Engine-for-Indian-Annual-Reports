# Phase 3 Document Intelligence Validation Report

## 1. Hybrid Architecture Implemented

Phase 3 replaces ad-hoc text extraction with a calibrated multi-stage Document Intelligence pipeline (`backend/app/services/`):

1. **Automatic Page Classification (`document_intelligence.py::classify_page_content`)**
   Classifies every PDF page into one of four distinct processing tiers:
   - `native_text`: Clean digital vector text (`word_count >= 15`, `image_count == 0`, low OCR noise) -> `PyMuPDF` positional + `pdfplumber` tables.
   - `mixed_content`: Clean vector text alongside embedded charts/stamps (`image_count > 0`, `ocr_noise_ratio < 0.032`) -> preserves crisp digital vector coordinates cleanly without wasteful full-page rasterization.
   - `scanned`: Zero or minimal embedded text (`< 80` chars or `< 15` words) -> triggers OpenCV + `RapidOCR` reconstruction.
   - `low_quality_ocr_scan`: Raster scan carrying corrupted embedded OCR (such as Jet Airways R24 `pp. 20–101`, `noise_ratio >= 0.032`) -> triggers targeted OpenCV + `RapidOCR` reconstruction on statutory/note anchors and multi-page continuations.

2. **OpenCV Image Preprocessing & Cell-Level Recovery (`document_intelligence.py`)**
   - **Adaptive Resolution Rendering:** `300 DPI` for primary financial statements (`balance_sheet`, `profit_and_loss`, `cash_flow`), `160–220 DPI` (`use_cls=False`) for scanned statutory notes, and `380 DPI` padded cell ROIs for ambiguous/missing values.
   - **Geometric Skew Correction:** `estimate_skew_angle()` (`Canny` + `HoughLinesP` horizontal rule projection) and `deskew_image()` (`cv2.warpAffine` bicubic). Verified on a synthetically skewed `1.8°` Steel Balance Sheet scan.
   - **Morphological Table Boundary Detection:** `detect_table_boundaries()` locates table grid contours via horizontal/vertical structural kernels.
   - **Multi-Variant Cell Cropping (`extract_cell_candidates_highres`):** Padded (`+22pt/-6pt`) white-bordered crops run `cell_raw_380dpi`, `cell_190dpi_area`, `cell_clahe_unsharp` (CLAHE + Gaussian unsharp mask), and `cell_adaptive_bin` (`fastNlMeansDenoising` + `adaptiveThreshold`), tracking `edge_clip_warning` and all alternative candidates without inventing missing digits.

3. **Accounting Consistency Validation (`consistency_validator.py`)**
   Validates extracted statements against formal identities:
   - `assets_sum_identity`: Non-current Assets + Current Assets = Total Assets
   - `balance_sheet_identity`: Equity + Total Liabilities = Total Assets
   - `liabilities_sum_identity`: Non-current Liabilities + Current Liabilities = Total Liabilities
   - `current_assets_ge_components` & `current_assets_full_footing`
   - `current_liabilities_ge_components` & `current_liabilities_full_footing`
   - `pl_total_income_identity` & `pl_income_expense_pbt_identity`
   - `cash_flow_reconciliation` & `bs_cf_cash_tieout`
   - `validate_cross_year_opening_closing` (Current comparative column vs prior closing balance)

4. **Multi-Page Scanned Financial Notes & Evidence Protection (`pdf_extractor.py`, `section_classifier.py`, `scoring_engine.py`)**
   - Prevents Auditor's Report introductory boilerplate or 1-line Governance/Balance Sheet footnotes from hijacking `balance_sheet`, `profit_and_loss`, `cash_flow`, `accounting_policies`, `related_party_transactions`, or `contingent_liabilities`.
   - Propagates multi-page Notes (`Note 45 pp. 86–87`, `Note 47 pp. 89–92`) until the next distinct numbered Note heading.
   - Marks unreadable or missing-on-scan disclosures in `insufficient_evidence_categories`, keeps warning severity separate from document extraction quality, and downgrades `risk_band` to `Provisional / Insufficient Evidence for Definitive Classification` whenever `>= 2` categories or `auditor_concerns` fail quality gates (`overall_confidence < 0.45`).

5. **Evidence Viewer & Auditable Analyst Corrections (`routes.py`, `ForensicComparisonPage.tsx`)**
   - Stores verbatim `raw_ocr_text`, 72-DPI PDF bounding box `bbox_json`, `alternative_candidates_json`, and `validation_checks_json` on every `FinancialLineItem`.
   - `GET /api/v1/reports/{id}/pages/{page}/image?x0=&y0=&x1=&y1=` renders original PDF page PNG with source bounding-box highlight (`687,541` bytes verified live on R24 p. 46 `[401.6, 301.5, 427.5, 311.1]`).
   - `PATCH /api/v1/line-items/{id}/correct` preserves immutable `original_amount` / `normalized_amount_crores` while appending timestamped analyst overrides and justifications into `correction_history_json`.

---

## 2. Verification Summary

- **Automated Backend Suite (`pytest backend/tests -v`):** Covers all 4 test modules including synthetic `1.8°` skewed scan recovery, mixed-content NBFC PDF, 6-equation consistency checks, multi-page Note continuity, provisional risk-band suppression, API page image rendering, auditable line-item correction, and Jet Airways R23/R24 validation.
- **Frontend Production Check (`npm run build` / `tsc -b && vite build`):** Exited `0` with 0 TypeScript errors.
- **Live Jet Airways Rerun (`Run #17` via `POST /api/v1/analyses/compare`):** Executed end-to-end against Reports `#23` and `#24` (`company_id = 4`).
