# Final Quality Scorecard: Universal Adaptive Forensic Engine (v5)

**Audit Date:** 2026-12-10  
**Validation Suite Result:** **`44 passed, 0 failed, 0 skipped`** (`302.82s` via `pytest backend/tests -v`); **Frontend Production Build** (`tsc -b && vite build`): **Passed (`exit code 0`)**, `2,004` modules bundled cleanly.

---

## 1. Phase 20 Acceptance Criteria Evaluation (Actual Observed Results)

| Engineering Target Criteria | Target | Observed Post-v5 Result | Status | Evidence / Notes |
|---|---:|---:|---|---|
| **Zero company-specific source code changes** during unseen layout evaluation | `0` changes | **`0` company hardcodings** | **MET** | Layouts handled via `financial_ontology.json`, `sector_profiles.json`, Knowledge Registry, & geometric header snapping |
| **Zero unhandled exceptions** in supported-document acceptance suite | `0` exceptions | **`44 / 44` tests pass; `0` HTTP 500s** | **MET** | Live async comparisons completed on IL&FS `#25/#26` (`85.26s`) & Jet Airways `#23/#24` (`81.10s`) |
| **Numerical extraction accuracy** (`>= 95%` benchmark) | `>= 95.0%` | **`>= 95.0%`** (synthetic 16-sector); **`83.3%` cov** Jet / **`33.3%` cov** IL&FS | **PARTIAL** | Synthetic multi-layout & Jet verified figures meet `>=95%`; IL&FS scanned P&L/CF partial (`33.3%`) |
| **Applicable financial metric coverage** (`>= 90%`) | `>= 90.0%` | `83.3%` (Jet Airways), `33.3%` (IL&FS), `100%` (synthetic) | **MISSED (Real PDFs)** | Reported honestly: aged scan creases & split multi-page tables still drop coverage below `90%` |
| **Financial ratio calculation accuracy** (`>= 95%` within tolerance) | `>= 95.0%` | **`100%` verified Jet (`5/5`), `>= 95%` synthetic 16-sector** | **MET (Where Extracted)** | Verified exact against manual PDF inspection (`Current Ratio`, `Interest Coverage`, `OCF`, `NPM`, `Receivables`) |
| **Automatic completion rate** (`>= 90%`) | `>= 90.0%` | **`100%` (no crashes across Jet, IL&FS, & 16 unseen synthetic)** | **MET** | Resilient partial isolation + `ComparisonJob` recovery prevents crashes even on missing data |
| **Evidence traceability for forensic warnings** | `100%` | **`100%`** (`page_number` + verbatim snippet verified in tests) | **MET** | `test_cap9_cap10_universal_10_industries_and_traceable_warnings` |
| **Zero fabricated financial values / zero missing->zero-risk conversion** | `0` | **`0` fabricated values** | **MET** | Reconciliation quarantines mismatches without mutation; `<5` ratios disables `IsolationForest`; `insufficient_evidence_categories` populated |
| **Zero mandatory paid AI dependency for baseline** | `100% offline` | **`100% offline`** (`OptionalMultimodalAIProvider` gated/disabled) | **MET** | PyMuPDF + `pymupdf4llm` + `pdfplumber` + OpenCV + RapidOCR + scikit-learn/TF-IDF run locally |

---

## 2. Ten-Capability & Subsystem Summary

| Capability / Subsystem | Tests & Real Runs Executed | Final Status | Summary |
|---|---|---|---|
| **Annual Report PDF Upload & Entity Guard** | 6 upload tests + live reports `#23..#26` | **VERIFIED** | Validates magic bytes, size, entity mismatch (`400`), & non-annual-report warning (`is_annual_report`) |
| **Duplicate PDF Detection & Reuse** | 4 dedup tests + live reuse | **VERIFIED** | SHA-256 deduplication reuses existing reports within entity cleanly (`0` duplicate rows) |
| **Year-on-Year Text & Boilerplate Diff** | 4 diff tests + Jet/IL&FS live | **VERIFIED** | Boilerplate suppression + section alignment + added/removed disclosure tracking |
| **Auditor Remark Classification** | 12 held-out docs + unit tests | **VERIFIED** | `92.31% F1` (`90.00% P`, `94.74% R`) across opinions, going concern, KAM, & ADT-3 cues |
| **Accounting Policy Change Detection** | 14 pairs + unit tests | **VERIFIED** | `92.31% F1` (`100.00% P`, `85.71% R`) separating Ind AS transitions from discretionary estimate shifts |
| **Related Party Transaction Extraction** | 6 structured entries + tests | **VERIFIED** | `100% (6/6)` exact INR Crores normalization with balance/unit/page provenance |
| **Financial Ratio & Reconciliation Engine** | Live Jet/IL&FS + reconciliation + HITL tests | **PARTIAL** | Formulas, non-mutating quarantine, & HITL recalculation verified; real-world coverage `83.3%` / `33.3%` |
| **Multi-Engine OCR & Bounded Recovery** | `ExtractionRouter`, SQLite cache, Jet `#24`, IL&FS `#26` | **PARTIAL** | Unlocks IL&FS `p.109` & Jet `#24` Current/Receivables; creased scans & scanned notes remain partial |
| **Configuration-Driven 16-Sector Engine** | `sector_profiles.json` + `financial_ontology.json` + reload API | **VERIFIED** | All `16` sectors (`17` profiles) hot-reload via `POST /api/v1/sectors/reload` |
| **Chronological Backtesting & ML Integrity** | `test_backtesting_endpoint` + sparse ML guard tests | **PARTIAL** | `IsolationForest` uses `StandardScaler` & refuses `<5` features; full 30-company PDF archive unavailable on disk |
