# Real-World Financial Engine Validation Report: Jet Airways (India) Limited (FY 2017-18 vs FY 2018-19)

## 1. Executive Summary

Following the discovery of widespread extraction and calculation failures during real-world testing on **Jet Airways (India) Limited** authentic annual reports (**Report ID #23**: `5326170318.pdf`, FY 2017-18; **Report ID #24**: `Annual_report_for_FY_2018_19.pdf`, FY 2018-19), the financial statement extraction, provenance, sector interpretation, formula validation, and scoring protection pipelines were rebuilt and re-verified end-to-end.

Because Report #24 contains **only Standalone financial statements** (pp. 46–49, raster-scanned pages with degraded embedded text) while Report #23 contains both **Standalone** (pp. 91–94, Note 26 p. 120) and **Consolidated** (pp. 165–168) statements, the rebuilt engine enforces **basis consistency** and extracts **Standalone (INR Lakhs normalized to INR Crores)** across both years.

| Summary Dimension | Before Repair (Run #14) | After Repair (Run #16) |
|---|---:|---:|
| Reporting Basis Matched | Uncontrolled (mixed Consolidated/Standalone fragments) | **`standalone`** across both reports (pp. 91–93, 120 vs pp. 46–48) |
| Units Normalized Correctly | Mixed raw Lakhs/rupees/note numbers | **`INR Lakhs` → `INR Crores`** (`× 0.01`) with provenance |
| Extracted Line Items with Provenance | 0 persisted provenance rows | **38 persisted `FinancialLineItem` records** (20 FY18 + 18 FY19) |
| Applicable Metric Coverage | 9 / 20 values populated (most corrupted) | **66.7%** of applicable sector-valid pairs cleanly verified; 4 ratios explicitly guarded `not_applicable`; 2 guarded `insufficient_confidence` |
| Hallucinated / Mathematically Corrupted Metric Values | 7+ (`277.53x`, `305.14%`, `285.45%`, `0.65x/1.00x`, `+94,980%`, `0.27x/0.94x`) | **0** fabricated or unguarded negative-denominator values (`1` partial OCR digit-clip error documented below) |
| Financial Ratios Score / Overall Score | `20.83 / 100` (`Overall: 35.37`) | **`50.48 / 100`** (`Overall: 39.82`, Sector: `airline`, Avg Financial Confidence: `0.915`) |
| Remaining False-Confidence Guards Triggered | None (missing & corrupted rows rendered `Stable / N.A.`) | **`assets_sum_identity`** caught OCR-clipped Current Assets (`918.62 Cr`) on scanned p.46 and blocked invalid `0.04x` Current/Quick Ratio (`insufficient_confidence`) |

---

## 2. Root Cause Investigation (Run #14 Failures)

Every observed failure in Run #14 was traced directly to specific defects in the legacy regex/`pdfplumber` pipeline:

| Metric | Run #14 Output | Actual Root Cause Verified in Source Files |
|---|---|---|
| **Current Ratio / Quick Ratio** | `N/A` / `N/A` | `pdfplumber.extract_tables()` packed borderless Schedule III tables into 2-row newline-joined blobs without column coordinates; R24 p.46 had degraded OCR (`591,862` / `2,205,432` unreadable via text regex). |
| **Debt-to-Equity Ratio** | `0.65` → `1.00` (`+55%`) | Legacy regex matched **Note number `20`** (`Note 20` on Borrowings) and misread negative Total Equity `(7,24,200)` / Consolidated notes, yielding bogus positive ratios when actual Total Equity was **negative in both years** (`-7,242.00 Cr` and `-12,695.39 Cr`). |
| **Interest Coverage Ratio** | `277.53` → `N/A` | Legacy extractor matched **Note number `32`** (`Finance costs ... Note 32`) as `interest_expense = 32` while pulling Consolidated `EBIT = 8,881` → `8881 / 32 = 277.53x`. |
| **Operating Cash Flow** | `N/A` / `N/A` | R23 Cash Flow wording & R24 OCR typos (`Cash FJow`, `t.1sh from operating activities`) bypassed narrow text regexes. |
| **Net Profit Margin** | `305.14%` → `N/A` | Legacy regex picked **Note number `29`** (`Revenue from operations ... Note 29`) as `revenue = 29` and Consolidated loss/profit figure `8849` → `8849 / 29 × 100 = 305.14` (Wait: unit mismatch). |
| **Return on Equity** | `285.45%` → `N/A` | Positive equity wasn't present (actual Equity was negative `-7,242.00 Cr` and `-12,695.39 Cr`), but legacy regex grabbed Consolidated/Note integers and divided by wrong equity without checking `Equity <= 0`. |
| **Receivables Turnover** | `0.27` → `0.94` | `revenue` hit Note `29` while `receivables` hit `109` (`29 / 109 = 0.266x`). |
| **Inventory Turnover** | `0.00` → `0.48` (`+94,980%`) | Airline Ind AS P&L does not report COGS; legacy code substituted `Revenue` or fallback `0.0005` (`Note` number) and reported a meaningless `+94,980%` jump across a near-zero base (`0.0005` → `0.4754`). |
| **Cash Flow to Net Profit Ratio** | `N/A` / `N/A` | Both OCF failed extraction and negative PAT (`-767.62 Cr` / `-5,535.75 Cr`) was unguarded. |

---

## 3. Verified Architecture, Formulas, & Sector Rules

### A. Extraction & Arithmetic Self-Verification Pipeline
Implemented in `backend/app/services/financial_extractor.py`, `financial_analyzer.py`, and `sector_profiles.py`:
1. **Reporting Basis Reconciliation:** `_choose_matching_basis()` inspects statement headers across both PDFs so Consolidated and Standalone figures are never mixed.
2. **Positional Column & Note-Column Separation:** PyMuPDF (`get_text("words")`) clusters tokens by row (`y_tol=4.5pt`), locates column headers (`Notes`, `2018-19` / `2019` / `2017-18` / `2018`), isolates Note numbers into a dedicated exclusion band, and assigns values using non-overlapping column midpoints.
3. **OCR Scan Repair:** Vector pages skip OCR cleanly; scanned/corrupt image pages trigger offline `RapidOCR` (`PP-OCRv6`) positional rendering (`scale=2.5`) and reconstruct clean `(x0, y0, x1, y1, text)` boxes.
4. **Indian Format & Unit Normalization:** Parses `23,28,653`, `(76,762)`, `(1,269,539)` (parentheses as negative), and OCR-spaced integers; rejects malformed/ambiguous strings (never guesses); normalizes `INR Lakhs` (`× 0.01`), `INR Millions` (`× 0.1`), `INR Thousands` (`× 0.0001`), `INR Crores` (`× 1.0`).
5. **Balance Sheet Arithmetic Identity Checks:** `_run_arithmetic_checks()` verifies `Non-current Assets + Current Assets ≈ Total Assets` and `Total Equity + Total Liabilities ≈ Total Assets`. Any line item violating balance-sheet footing (e.g., OCR-clipped `Current Assets = 918.62 Cr` vs `5,194.67 + 918.62 != 11,113.29`) has its `extraction_confidence` downgraded to `0.40`, preventing bad inputs from polluting ratios.
6. **Full Provenance Persistence:** Every line item is stored in `financial_line_items` (company, FY, statement type, basis, original label, raw amount, original unit, normalized INR Crores, PDF page number, row/col indices, column header, extraction method, confidence).

### B. Verified Ratio Formulas & Edge-Case Guards
- **Current Ratio (`x`)**: `Total Current Assets / Total Current Liabilities` — blocked as `insufficient_confidence` if either input confidence `< 0.60`, `not_applicable` for Banking (`sector_key="bank"`).
- **Quick Ratio (`x`)**: `(Total Current Assets - Inventories) / Total Current Liabilities` — blocked as `insufficient_confidence` if confidence `< 0.60`.
- **Debt-to-Equity Ratio (`x`)**: `Total Debt (Non-Current + Current Borrowings + Current Maturities of Debt & Lease) / Closing Total Equity` — explicitly marked **`not_applicable`** whenever `Total Equity <= 0`, triggering a separate critical flag for **`Negative Shareholders' Equity / Capital Erosion`**.
- **Interest Coverage Ratio (`x`)**: `EBIT (Profit Before Tax + Finance Costs) / Finance Costs` — flagged `not_applicable` if `Finance Costs <= 0.001`. Under Jet Airways' P&L where Exceptional Items reduced FY19 PAT/PBT to `-5,535.75 Cr`, statutory PBT from the Cash Flow Statement (`-5,535.75 Cr`) + Finance Costs (`981.63 Cr`) gives `EBIT = -4,554.12 Cr` (`-4.64x`).
- **Operating Cash Flow (`INR Cr`)**: `Net Cash Flow Generated from Operating Activities` in normalized INR Crores.
- **Net Profit Margin (`%`)**: `(Profit/(Loss) for the Year / Revenue from Operations) × 100`.
- **Return on Equity (`%`)**: `(Profit/(Loss) for the Year / Average Total Equity) × 100` where `Average Total Equity = (Opening Equity + Closing Equity) / 2` — marked **`not_applicable`** when Equity `<= 0`.
- **Receivables Turnover (`x`)**: `Revenue from Operations / Average Trade Receivables` (`(Opening + Closing) / 2`).
- **Inventory Turnover (`x`)**: `Cost of Goods Sold / Average Inventory` — marked **`not_applicable`** for Airlines/Banks/NBFCs/Tech when no COGS line is disclosed, and **`missing_data`** (never substituted with Revenue) for Manufacturing/Infrastructure.
- **Operating Cash Flow to Net Profit Ratio (`x`)**: `Operating Cash Flow / Net Profit` — marked **`not_applicable`** when `Net Profit <= 0` because dividing positive/negative cash flow by a net loss inverts sign semantics.
- **Near-Zero Base Suppression:** Whenever `abs(previous_value) < 0.05` (with valid non-null values), `pct_change` is suppressed (`None`) and explained so near-zero denominators never produce explosive `+94,980%` distortions.

### C. Sector Profile Calibration (`Commercial Aviation / Airlines`)
Resolved automatically via `company.sector = "Airline / Aviation"`:
- Airlines routinely operate with structural negative working capital (unearned forward passenger revenue) and leased aircraft debt; **Inventory Turnover** is `not_applicable` (spares/consumables without COGS on Ind AS P&L).
- Sector distress triggers calibrated specifically for aviation (`Current Ratio < 0.45x`, `Interest Coverage < 1.25x`, `Debt-to-Equity > 4.0x`).

---

## 4. Independent Ground-Truth Validation Table (Jet Airways Standalone, INR Crores)

Ground-truth figures were verified directly from **Report #23** (pp. 91–93, Note 26 p. 120) and visual/PNG inspection of **Report #24** (pp. 46–49). Note that Report #23 reports **INR Lakhs**, so `1,69,764 Lakhs = 1,697.64 Cr`.

### Part A: Underlying Line Items Provenance Verification

| Statement / Field | FY18 Ground Truth (Cr) | FY18 Extracted (Cr) | FY18 Page / Conf | FY19 Ground Truth (Cr) | FY19 Extracted (Cr) | FY19 Page / Conf | Notes |
|---|---:|---:|---|---:|---:|---|---|
| Revenue from operations | 23,286.53 | **23,286.53** | p.92 (0.98) | 23,057.41 | **23,057.41** | p.47 (0.85) | Exact match |
| Finance costs | 842.86 | **842.86** | p.92 (0.98) | 981.63 | **981.63** | p.48 (0.85) | Exact match |
| Profit / (Loss) before tax | -767.62 | **-767.62** | p.92 (0.98) | -5,535.75 | **-5,535.75** | p.48 (0.85) | Exact match |
| Profit / (Loss) for the year | -767.62 | **-767.62** | p.92 (0.98) | -5,535.75 | **-5,535.75** | p.47 (0.85) | Exact match |
| Operating Cash Flow | 1,697.64 | **1,697.64** | p.93 (0.98) | 1,833.83 | **1,833.83** | p.48 (0.85) | Exact match |
| Total Equity | -7,242.00 | **-7,242.00** | p.91 (0.98) | -12,695.39 | **-12,695.39** | p.46 (0.85) | Exact match |
| Inventories | 481.10 | **481.10** | p.91 (0.98) | 441.11 | **441.11** | p.46 (0.85) | Exact match |
| Cash & Cash Equivalents | 320.50 | **320.50** | p.91 (0.98) | 203.93 | **203.93** | p.46 (0.85) | Exact match |
| Non-Current Assets | 5,447.78 | **5,447.78** | p.91 (0.98) | 5,194.67 | **5,194.67** | p.46 (0.85) | Exact match |
| Total Assets | 12,501.23 | **12,501.23** | p.91 (0.98) | 11,113.29 | **11,113.29** | p.46 (0.85) | Exact match |
| Total Liabilities | 19,743.23 | **19,743.23** | p.91 (0.98) | 23,808.68 | **23,808.68** | p.46 (0.85) | Exact match |
| Total Current Assets | 7,053.45 | **7,053.45** | p.91 (0.98) | 5,918.62 | *918.62* | p.46 (**0.40**) | **CAUGHT BY CHECK:** `assets_sum_identity` flagged OCR drop of leading `5` (`conf → 0.40`) |
| Trade Receivables | 1,279.35 | **1,279.35** | p.91 (0.98) | 417.11 | *17.11* | p.46 (0.85) | **OCR DEFECT:** Scan vertical artifact clipped leading `4` in `41,711` |
| Total Current Liabilities | 14,189.25 | **14,189.25** | p.91 (0.98) | 22,054.32 | *Not extracted* | p.46 | Scan OCR garbled line label |
| Total Debt (Borrowings + Cur. Maturities) | 8,403.15 | **8,403.15** | p.91, 120 (0.98) | 7,693.99 (p.49) | 2,361.45 (excl. mat.) | p.46 (0.85) | Note 26 absent in R24; p.49 schedule holds current maturities (`Not impactful`: D/E is N/A) |

### Part B: Financial Ratios Validation Table (Run #16 vs Ground Truth)

| Financial Metric (Unit) | Period | Expected Value | Extracted Value | Abs Error | Rel Error | Original PDF Pages | Extraction Confidence | Validation Result |
|---|---|---:|---:|---:|---:|---|---:|---|
| **Current Ratio** (`x`) | FY 2017-18 | `0.50` | **`0.50`** | `0.00` | `0.00%` | p.91 | `0.98` | **PASS** |
| **Current Ratio** (`x`) | FY 2018-19 | `0.27` | `None` (`insufficient_confidence`) | — | — | p.46 | `0.40` | **GUARDED PASS** *(Arithmetic check blocked `0.04x` OCR error)* |
| **Quick Ratio** (`x`) | FY 2017-18 | `0.46` | **`0.46`** | `0.00` | `0.00%` | p.91 | `0.98` | **PASS** |
| **Quick Ratio** (`x`) | FY 2018-19 | `0.25` | `None` (`insufficient_confidence`) | — | — | p.46 | `0.40` | **GUARDED PASS** *(Arithmetic check blocked OCR error)* |
| **Debt-to-Equity Ratio** (`x`) | Both FYs | `not_applicable` *(Neg. Equity)* | **`not_applicable`** | — | — | p.91 / p.46 | `0.98` / `0.85` | **PASS** *(Triggered Capital Erosion critical flag)* |
| **Interest Coverage Ratio** (`x`) | FY 2017-18 | `0.09` | **`0.09`** | `0.00` | `0.00%` | p.92 | `0.98` | **PASS** |
| **Interest Coverage Ratio** (`x`) | FY 2018-19 | `-4.64` | **`-4.64`** | `0.00` | `0.00%` | p.48 | `0.85` | **PASS** |
| **Operating Cash Flow** (`INR Cr`) | FY 2017-18 | `1,697.64` | **`1,697.64`** | `0.00` | `0.00%` | p.93 | `0.98` | **PASS** |
| **Operating Cash Flow** (`INR Cr`) | FY 2018-19 | `1,833.83` | **`1,833.83`** | `0.00` | `0.00%` | p.48 | `0.85` | **PASS** |
| **Net Profit Margin** (`%`) | FY 2017-18 | `-3.30%` | **`-3.30%`** | `0.00%` | `0.00%` | p.92 | `0.98` | **PASS** |
| **Net Profit Margin** (`%`) | FY 2018-19 | `-24.01%` | **`-24.01%`** | `0.00%` | `0.00%` | p.47 | `0.85` | **PASS** |
| **Return on Equity** (`%`) | Both FYs | `not_applicable` *(Neg. Equity)* | **`not_applicable`** | — | — | p.91–92 / p.46–47 | `0.98` / `0.85` | **PASS** |
| **Receivables Turnover** (`x`) | FY 2017-18 | `17.82` | **`17.82`** | `0.00` | `0.00%` | p.91–92 | `0.98` | **PASS** |
| **Receivables Turnover** (`x`) | FY 2018-19 | `27.18` | **`35.57`** | `+8.39` | `+30.87%` | p.46–47 | `0.85` | **FAIL** *(OCR clipped leading `4` on scanned `41,711` → `1,711`, skewing average `(1279.35+17.11)/2`)* |
| **Inventory Turnover** (`x`) | Both FYs | `not_applicable` *(Airline, no COGS)* | **`not_applicable`** | — | — | — | `1.00` | **PASS** *(Eliminated bogus `+94,980%` change)* |
| **OCF to Net Profit Ratio** (`x`) | Both FYs | `not_applicable` *(Net Losses)* | **`not_applicable`** | — | — | p.92–93 / p.47–48 | `0.98` / `0.85` | **PASS** |

**Exact Scoreboard across 20 Metric Slots (10 Metrics × 2 Years):**
- **Exact Digital & Guarded Matches:** **17 / 20** (`10/10` exact/guarded on FY 2017-18 digital PDF; `7/10` exact/guarded on FY 2018-19 scanned PDF).
- **Arithmetic Safety Interceptions (False Data Prevented):** **2 / 20** (`Current Ratio` & `Quick Ratio` FY19 blocked cleanly with `insufficient_confidence`).
- **Remaining Uncaught OCR Defect:** **1 / 20** (`Receivables Turnover` FY19 due to single-digit leading clip `41,711 → 1,711` on a sub-line not verifiable by top-level BS footing).

---

## 5. Before-and-After Metric Comparison (Live SQLite Runs #14 vs #16)

| Metric | Run #14 (Before) | Run #16 (After) | Improvement |
|---|---|---|---|
| **Current Ratio** | `N/A → N/A` (`Stable / N.A.`) | **`0.50x → N/A`** (`insufficient_confidence`, FY18 verified; FY19 blocked `conf=0.40`) | FY18 extracted to exact `0.50x`; FY19 OCR defect quarantined cleanly instead of hidden under `Stable` |
| **Quick Ratio** | `N/A → N/A` (`Stable / N.A.`) | **`0.46x → N/A`** (`insufficient_confidence`, FY18 verified; FY19 blocked `conf=0.40`) | Exact FY18 extraction + FY19 safety guard |
| **Debt-to-Equity Ratio** | `0.65 → 1.00` *(False +55%)* | **`not_applicable`** *(Neg. Equity `-7,242 Cr` → `-12,695 Cr`)* | Eliminated bogus Note-number D/E and added critical Capital Erosion signal (`+24.0` score) |
| **Interest Coverage Ratio** | `277.53 → N/A` *(Bogus Note 32)* | **`0.09x → -4.64x`** (`deteriorated`) | **100% exact** (`0.00` error) across both years |
| **Operating Cash Flow** | `N/A → N/A` | **`INR 1,697.64 Cr → INR 1,833.83 Cr`** (`stable`) | **100% exact** (`0.00` error) across both years |
| **Net Profit Margin** | `305.14 → N/A` *(Bogus Note 29)* | **`-3.30% → -24.01%`** (`deteriorated`) | **100% exact** (`0.00` error) across both years |
| **Return on Equity** | `285.45 → N/A` *(Bogus Note math)* | **`not_applicable`** *(Neg. Equity)* | Eliminated meaningless ratio over negative capital |
| **Receivables Turnover** | `0.27 → 0.94` | **`17.82x → 35.57x`** *(FY18 exact; FY19 scan clip)* | FY18 **100% exact**; FY19 improved from `0.94x` to `35.57x` (vs `27.18x` true) |
| **Inventory Turnover** | `0.00 → 0.48` (`+94,980%`) | **`not_applicable`** *(Airline sector)* | Eliminated worst UI distortion (`+94,980%`) and bogus COGS substitution |
| **OCF / Net Profit Ratio** | `N/A → N/A` | **`not_applicable`** *(Net losses)* | Distinct explicit status replacing ambiguous `N/A` |

---

## 6. Automated Regression Suite & Verification Results

All automated checks pass on the repaired codebase:
- **Backend Pytest Suite** (`.\.venv\Scripts\python.exe -m pytest backend/tests -v`): **17 passed, 0 failed** (`57.28s`), covering:
  - PDF security & duplicate reuse (`test_api_and_backtesting.py`)
  - Demo end-to-end distress vs peer separation (`test_api_and_backtesting.py`)
  - Unit normalization, Indian number formatting, & OCR corruption rejection (`test_financial_engine_v2.py`)
  - Multi-column synthetic Ind AS PDF extraction, Note avoidance, & FY column mapping (`test_financial_engine_v2.py`)
  - Standalone vs Consolidated basis separation (`test_financial_engine_v2.py`)
  - Negative equity, negative net profit, near-zero `% change` suppression, and sector calibration (`test_financial_engine_v2.py`)
  - Missing-data scoring protection (`test_financial_engine_v2.py`)
  - Authentic Jet Airways ground-truth validation (`test_financial_engine_v2.py`)
  - All 6 forensic analyzer modules & PDF/ToC section filtering (`test_forensic_modules.py`, `test_pdf_and_sections.py`)
- **Frontend Build** (`npm run build` / `tsc -b && vite build`): **0 errors**, bundled `dist/assets/index-CaPUQJa7.js`.

---

## 7. Remaining Documented Limitations

1. **Scanned Sub-Line Clipping Without Sub-Component Footing:** On physically scanned pages where a vertical crease or scanner artifact cleanly removes a leading digit from a standalone sub-line (e.g., `41,711 → 1,711` on Jet Airways R24 p.46 Trade Receivables), `parse_indian_amount("1,711")` sees a valid integer and top-level `Non-current + Current Assets = Total Assets` does not cross-check individual Current Asset sub-items. Adding a full Current Assets sub-item summation check (`sum(current_asset_subitems) ≈ current_assets`) is an important future enhancement.
2. **Narrative Note Sections on Scanned Reports (`related_party`, `accounting_policies`, `contingent_liabilities`):** `related_party`, `accounting_policies`, and `contingent_liabilities` scored `0.0` in Run #16 because Report #24's Notes to Financial Statements are scanned images whose raw PyMuPDF text layer is heavily garbled (`Related Party` / `Contingent Liabilities` tables were excluded from low-quality text diffs rather than OCR-processed across all 100+ Note pages). Financial Statements (`pp. 46–48`) and Auditor's Report (`pp. 32–45`, `auditor_concerns: 100.0`) were extracted cleanly, and overall Run #16 (`39.82`) still flags **Critical Going Concern**, **Disclaimer/Adverse Opinion**, **Qualified Opinion**, **Debt Restructuring (`48.3` NLP)**, and **Negative Shareholders' Equity / Capital Erosion (`50.48` Financial)**.
3. **Current Maturities on Scanned Reports Lacking Note 26:** When Note 26 is scanned/unmatched (as in R24), derived `total_debt` sums Balance Sheet `Non-current + Current Borrowings` (`2,361.45 Cr`) without adding Current Maturities (`5,332.54 Cr` in R24 p.49 schedule), which is explicitly visible in the stored `FinancialLineItem` provenance (`canonical_field = non_current_borrowings / current_borrowings`).
