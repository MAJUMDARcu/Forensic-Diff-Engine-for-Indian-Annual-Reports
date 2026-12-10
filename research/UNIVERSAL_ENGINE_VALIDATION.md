# Universal Sector-Adaptive Forensic Intelligence Engine — Engineering Audit & Validation Report

**Date:** 2026-12-10  
**Scope:** Full-stack upgrade and engineering audit of the Forensic Diff Engine for Indian Corporate Annual Reports (`backend/`, `frontend/`, `research/`).

---

## 1. Original Limitations Identified in Audit

An audit of the pre-v4 codebase identified the following architectural, analytical, and operational limitations:

1. **Missing Currency Scale Normalizations & Hardcoded Borrowings Note Lookup:**
   - `UNIT_PATTERNS` in `backend/app/services/financial_extractor.py` lacked support for `INR Billions` (`100.0`) and raw `INR Rupees` (`1e-7`) headings.
   - Non-current debt reclassification previously relied on matching a literal `"note 26"` pattern instead of generalizing across arbitrary Ind AS borrowing note numbers containing current maturities.
2. **No Automatic Legal Entity Identification (`CIN` / `BSE` / `NSE` / Accounting Standard):**
   - Company onboarding required manual registration before uploading PDFs, risking entity mix-ups and lacking automated CIN, ISIN, reporting basis (`standalone` / `consolidated`), accounting standard (`Ind AS` / `IGAAP` / `RBI` / `IRDAI`), or period-chronology enforcement across comparisons.
3. **Partial Sector Coverage (7 Profiles):**
   - `sector_profiles.py` covered 7 sector keys (`airline`, `bank`, `nbfc`, `manufacturing`, `infrastructure`, `technology`, `general`) and lacked calibrated profiles and regulatory indicators for `insurance`, `pharmaceuticals`, `fmcg`, `energy_utilities`, and `real_estate`, as well as explicit `requires_manual_confirmation` flags.
4. **Forensic Module & Scoring Gaps:**
   - `auditor_analyzer.py` did not explicitly track statutory auditor resignations / Form `ADT-3` midterm vacancies.
   - `nlp_analyzer.py` lacked dedicated risk lexicons for `liquidity_refinancing`, `asset_impairment`, and `capital_adequacy_solvency` (`CRAR`, `Solvency Ratio`, `USFDA`, `RERA`), and had narrower boilerplate negation filtering.
   - `scoring_engine.py` could double-count Going Concern flags emitted by both Auditor and MD&A NLP modules, lacked disentangled 5-dimension risk scoring (`financial_distress`, `governance`, `accounting`, `regulatory`, `disclosure`), and omitted `financial_relevance` and `recommended_verification` guidance fields on flags.
5. **Synchronous Upload Bottleneck & KPI Inflation:**
   - `/api/v1/reports/upload` blocked the HTTP connection during full hybrid OCR extraction, offered no progress telemetry or retry path, and repeated runs of the same `(company_id, previous_report_id, current_report_id)` pair inflated `/api/v1/dashboard` counts.
6. **Backtesting Mixing & Latency:**
   - Historical backtesting lacked explicit separation between `pre_distress`, `post_distress_confirmation`, and `synthetic_demo` evaluations and did not expose authentic ground-truth accuracy summaries alongside execution latency.

---

## 2. Implemented Improvements & Architecture Changes

### Backend Architecture Upgrades
- **Automatic Entity Identification ([company_identifier.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/company_identifier.py)):**
  - `identify_company_metadata()` extracts Corporate Identity Number (`CIN`), `ISIN`, `BSE` code, `NSE` symbol, legal name (`To the Members of ...` / header patterns), detected fiscal year (`FY YYYY-YY`), reporting basis, accounting standard (`Ind AS`, `IGAAP`, `RBI Banking Regulation Act`, `IRDAI`), reporting unit, and preliminary industry classification across 12 sectors.
  - `validate_comparison_compatibility()` enforces matching `CIN`, matching entity tokens, chronological order (`curr_fy > prev_fy`), and compatible financial scopes (rejecting `standalone` vs `consolidated` mismatches with HTTP 400).
- **12-Sector Adaptive Profiles ([sector_profiles.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/sector_profiles.py)):**
  - Expanded `SECTOR_PROFILES` to 12 profiles: `airline`, `bank`, `nbfc`, `insurance`, `manufacturing`, `infrastructure`, `technology`, `pharmaceuticals`, `fmcg`, `energy_utilities`, `real_estate`, and `general`.
  - Added `regulatory_framework`, `key_warning_indicators`, `caveats`, and `requires_manual_confirmation`.
- **Universal Scale & Borrowings Generalization ([financial_extractor.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/financial_extractor.py)):**
  - Added `INR Billions` (`100.0`) and `INR Rupees` (`1e-7`) multipliers in `UNIT_PATTERNS`.
  - Generalized `"borrowings_note"` classification (`re.search(r"\bnote\s+\d+\b", head)` plus `current maturities` body match) so any Ind AS note numbering scheme is discovered cleanly without company-specific hardcoding.
  - Exposed per-table (`table_confidences`) and per-page (`page_confidences`) extraction reliability dictionaries.
- **Forensic Analyzers & Scoring ([auditor_analyzer.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/auditor_analyzer.py), [nlp_analyzer.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/nlp_analyzer.py), [scoring_engine.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/scoring_engine.py)):**
  - Added `auditor_resignation_turnover` (Form `ADT-3` / casual vacancy), sector/regulatory NLP lexicons (`liquidity_refinancing`, `asset_impairment`, `capital_adequacy_solvency`), and expanded `BENIGN_NEGATION_RE` boilerplate filtering.
  - Added duplicate flag suppression (`seen_flag_keys`), 50% cross-module Going Concern penalty deduplication, 5 disentangled `risk_dimensions`, and guaranteed `financial_relevance` + `recommended_verification` annotations on both substantive and diagnostic flags.
- **Production Async Workflow, Non-Destructive Schema & Exports ([routes.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/api/routes.py), [db_models.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/models/db_models.py), [session.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/database/session.py)):**
  - Added `GET /api/v1/sectors`, `PATCH /api/v1/companies/{company_id}/sector`, async job endpoints (`POST /api/v1/reports/upload-async`, `GET /api/v1/upload-jobs/{job_id}`, `POST /api/v1/upload-jobs/{job_id}/retry`), and export endpoint (`GET /api/v1/analyses/{analysis_id}/export?format=json|markdown|html`).
  - Added deduplication in `get_dashboard()` grouping by `(company_id, previous_report_id, current_report_id)` so repeated runs do not inflate KPIs or recent lists.
- **Chronological Backtesting Upgrade ([backtesting.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/backtesting.py)):**
  - Added `detection_window` separation (`pre_distress`, `healthy_peer`, `post_distress_confirmation`), `authentic_real_world_cases` DB evaluation against verified Jet Airways ratios, `synthetic_demo_cases` isolation, and per-case latency/coverage telemetry.

### Frontend Improvements (Dark Terminal Theme Preserved)
- [DashboardPage.tsx](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/frontend/src/pages/DashboardPage.tsx): Async PDF upload progress bar, retry trigger for failed jobs, and automatic company/CIN/sector identification toggle for previously unseen companies.
- [CompanyAnalysisPage.tsx](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/frontend/src/pages/CompanyAnalysisPage.tsx): Auto-detected `CIN`/`BSE`/`NSE` badges, 12-sector selector & confirmation button, statement-level confidence breakdown, 5-dimension risk bars, deduplicated multi-year Risk Trend chart, and `Markdown`/`HTML`/`JSON` report downloads.
- [EvidenceViewerPage.tsx](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/frontend/src/pages/EvidenceViewerPage.tsx): Added `Financial Relevance` and `Analyst Verification` blocks per flag.
- [BacktestingPage.tsx](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/frontend/src/pages/BacktestingPage.tsx): Separated Pre-Distress LOCO cases, Authentic Real-World Evaluations, and Synthetic Demo Runs cleanly.

---

## 3. Automated Test & Build Results

| Verification Suite | Scope | Result | Timing / Notes |
|---|---|---|---|
| Backend `pytest backend/tests -v` | All 29 tests across `test_api_and_backtesting.py` (3), `test_document_intelligence_v3.py` (6), `test_financial_engine_v2.py` (6), `test_forensic_modules.py` (4), `test_pdf_and_sections.py` (4), `test_universal_engine_v4.py` (6) | **29 passed, 0 failed, 0 skipped** | `156.89s` (includes real Jet Airways PDF hybrid OCR + ground-truth tests) |
| Frontend `npm run build` (`tsc -b && vite build`) | Strict TypeScript type-checking and Vite production bundle | **Passed (`exit code 0`)** | 2,004 modules transformed; `dist/assets/index-BqVjlMf_.js` (726.29 kB) |
| Live Server Endpoint Verification | Restarted Uvicorn (`127.0.0.1:8000`) & Vite (`127.0.0.1:5173`) on persisted SQLite DB | **Passed (`HTTP 200`)** | `/sectors` returned 12 profiles; Jet Airways v4 run `#24` (`overall_score=48.55`, `flags=14`, `export_md_len=13858` bytes); `/dashboard` remained deduplicated at `total_analyses=14` |

---

## 4. Real-World & Benchmark Validation Results

### A. Authentic Stored Annual Reports (`data/forensic_diff.sqlite`)
1. **Jet Airways (India) Limited — FY 2017-18 (`Report #23`) vs FY 2018-19 (`Report #24`):**
   - **Window Classification:** `post_distress_confirmation` (operations suspended on `2019-04-17` before FY 2018-19 AGM publication; excluded from pre-distress early-warning claims).
   - **Latest v4 Run (`#24`):** Overall Score `48.55/100`, Financial Data Coverage `83.3%`, Financial Extraction Confidence `92.0%`, `14` flags emitted.
   - **Disentangled Risk Dimensions (Run `#24`):** Financial Distress `57.27`, Governance `18.59`, Accounting `55.00`, Regulatory `0.00`, Disclosure `67.15`.
   - **Verified Ground-Truth Ratio Accuracy (`Run #21` audited via `/api/v1/backtesting/run`):** `10/10` (`100%`) verified matches:
     - FY 2017-18: OCF `1697.64 Cr`, Net Profit Margin `-3.30%`, Interest Coverage `0.09x`, Receivables Turnover `17.82x`, Current Ratio `0.50x`.
     - FY 2018-19: OCF `1833.83 Cr`, Net Profit Margin `-24.01%`, Interest Coverage `-4.64x`, Receivables Turnover `27.18x`, Current Ratio `0.27x`.
2. **Infrastructure Leasing & Financial Services Limited (`Run #23`, FY 2017-18 vs FY 2018-19):**
   - **Overall Score:** `45.35/100` (`40-59: Moderate warning signals`).
   - **Financial Data Coverage:** `12.5%` (Confidence `92.0%`) — demonstrating that low statement coverage on complex NBFC/infrastructure filings triggers Insufficient Evidence protections cleanly rather than manufacturing fake financial figures.

### B. Chronological LOCO Pre-Distress Benchmark (`N = 10`: 4 Distressed Cases vs 6 Healthy Peers)
- **Data Source Disclosure:** Evaluated from `documented_benchmark_excerpt` vectors in `HISTORICAL_CASES_SPEC` because full pre-event authentic PDF pairs for IL&FS, DHFL, Jet Airways (`FY 2016-17 vs FY 2017-18`), Reliance Capital, and the 6 peer companies are not yet stored in `data/historical_cases/` and `data/peer_companies/`.
- **Combined Model (`threshold = 40.0`):** `Precision = 1.0`, `Recall = 1.0`, `F1 = 1.0`, `FPR = 0.0`, `FNR = 0.0`, `ROC-AUC = 1.0` (`TP=4, FP=0, FN=0, TN=6`).
- **Statistical Caveat:** Sample size is small (`N=10`) and excerpt-backed; these metrics are exploratory case-study benchmarks, not calibrated population-level fraud probabilities.

---

## 5. Supported Industries & Remaining Limitations

### Supported Industry Profiles (`12`)
`airline` (Aviation), `bank` (Banking - RBI Schedule III), `nbfc` (NBFC & Housing Finance), `insurance` (Insurance - IRDAI), `manufacturing`, `infrastructure` (EPC / BOT), `technology` (IT & Software Services), `pharmaceuticals`, `fmcg`, `energy_utilities`, `real_estate` (RERA / Ind AS 115), and `general` (`requires_manual_confirmation=True`).

### Remaining Limitations & Unsupported Scenarios
1. **Unpopulated Authentic Pre-Event Archive:** `data/historical_cases/` and `data/peer_companies/` currently do not contain full PDFs for IL&FS, DHFL, Reliance Capital, or healthy listed peers, so pre-distress LOCO metrics remain excerpt-backed until full filings are uploaded.
2. **Legacy Non-Ind AS Insurer/Bank Tabular Ratios:** Insurance (IRDAI Form A/B/RA) and Banking (RBI Form A/B Advances/CASA/CRAR schedules) disable incompatible Schedule III liquidity/working-capital ratios safely, but automated extraction of insurer Solvency Ratio tables or bank Gross/Net NPA schedules is still partial and relies partly on NLP/note extraction + analyst review.
3. **Dense Embeddings Offline Mode:** When HuggingFace sentence-transformer weights are absent in the local cache (`~/.cache/huggingface`), `nlp_analyzer.py` deterministically uses TF-IDF n-gram cosine similarity instead of downloading weights at runtime.
4. **Post-Upgrade Metadata on Legacy Stored Rows:** Previously ingested PDFs (`Reports #23` and `#24`) carry `{}` in `detected_metadata_json` until re-ingested through `/reports/upload-async` (legacy comparisons still resolve correctly).

---

## 6. Reproducibility Instructions

```powershell
# 1. Run full backend test suite (29 unit, document intelligence, v4 API, and authentic Jet Airways checks)
.\.venv\Scripts\python.exe -m pytest backend/tests -v

# 2. Build frontend TypeScript & Vite production bundle
Set-Location frontend; npm run build

# 3. Run FastAPI backend & Vite frontend locally
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
Set-Location frontend; npm run dev -- --host 127.0.0.1 --port 5173
```
