# Real-World & Independent Benchmark Report

**Date:** 2026-12-10  
**Strict Separation Policy:** Development fixtures (`test_forensic_modules.py`, `sample_demo`) are strictly excluded from all metrics reported below. Independent held-out fixtures (`test_capability_validation.py`) and authentic corporate PDFs in `data/forensic_diff.sqlite` are reported separately.

---

## 1. Authentic Real-World Corporate Evaluations (`data/forensic_diff.sqlite`)

### Case A: Jet Airways (India) Limited — FY 2017-18 (`Report #23`) vs FY 2018-19 (`Report #24`)
- **Chronological Window:** `post_distress_confirmation` (operations suspended `2019-04-17` prior to FY 2018-19 AGM publication; excluded from pre-distress lead-time claims).
- **Document Profile:**
  - `Report #23` (FY 2017-18): 237 pages, `is_scanned=False`, extraction quality `0.989`.
  - `Report #24` (FY 2018-19): 101 pages, `is_scanned=True` (embedded noisy OCR + OpenCV/RapidOCR hybrid cell reconstruction), extraction quality `0.803`.
- **v4 Engine Run (`#24`):**
  - Overall Score: **`48.55 / 100`** (`40-59: Moderate warning signals`)
  - Financial Data Coverage: **`83.3%`** | Financial Extraction Confidence: **`92.0%`**
  - Disentangled Risk Dimensions: Financial Distress `57.27`, Governance `18.59`, Accounting `55.00`, Regulatory `0.00`, Disclosure `67.15`
  - Traceable Flags: **`14 / 14` (`100.0%`)** with verified source page numbers and verbatim evidence snippets.
- **Verified Ground-Truth Financial Ratio Accuracy (Run `#21` / `#24` Match: `10 / 10 = 100.0%`):**

| Metric | FY 2017-18 Expected | FY 2017-18 Observed | FY 2018-19 Expected | FY 2018-19 Observed | Status |
|---|---:|---:|---:|---:|---|
| Current Ratio | `0.50x` | `0.50x` | `0.27x` | `0.27x` | PASS (`deteriorated`) |
| Quick Ratio | `0.46x` | `0.46x` | Suppressed | `None` | Honest (`insufficient_confidence`) |
| Interest Coverage Ratio | `0.09x` | `0.09x` | `-4.64x` | `-4.64x` | PASS (`deteriorated`) |
| Operating Cash Flow | `1,697.64 Cr` | `1,697.64 Cr` | `1,833.83 Cr` | `1,833.83 Cr` | PASS (`stable`) |
| Net Profit Margin | `-3.30%` | `-3.30%` | `-24.01%` | `-24.01%` | PASS (`deteriorated`) |
| Receivables Turnover | `17.82x` | `17.82x` | `27.18x` | `27.18x` | PASS (`improved`) |
| Debt-to-Equity & ROE | `N/A` (negative equity) | `None` | `N/A` (`-12,695.39 Cr`) | `None` | PASS (`not_applicable`) |
| Inventory Turnover & OCF/PAT | `N/A` (airline / net loss) | `None` | `N/A` | `None` | PASS (`not_applicable`) |

---

### Case B: Infrastructure Leasing & Financial Services Limited — FY 2017-18 (`Report #25`) vs FY 2018-19 (`Report #26`)
- **Chronological Window:** `authentic_monitoring` (`Run #23`)
- **Document Profile:**
  - `Report #25` (FY 2017-18): 334 pages, `is_scanned=False`, quality `0.964`, scope `mixed_consolidated_and_standalone`.
  - `Report #26` (FY 2018-19): 192 pages, `is_scanned=True`, quality `0.898`, scope `mixed_consolidated_and_standalone`.
- **v4 Engine Run (`#23`):**
  - Overall Score: **`45.35 / 100`** (`40-59: Moderate warning signals`)
  - Financial Data Coverage: **`12.5%`** | Insufficient Evidence Categories: **`["financial_ratios"]`**
  - Extracted Metrics: Operating Cash Flow `-4,290.92 Cr` -> `-5,215.25 Cr` (`stable`), FY19 Interest Coverage `-20.28x`, FY19 Net Profit Margin `-3,242.89%`. All unresolved Balance Sheet/P&L metrics (`Current Ratio`, `Quick Ratio`, `D/E`, `ROE`, `Receivables Turnover`) were explicitly marked **`missing_data`** and excluded from ratio penalties (`0` fabricated figures).
  - Traceable Flags: **`10 / 10` (`100.0%`)**.

---

## 2. Independent Held-Out Benchmark Summary (`task-1340` & `task-1345`)

| Benchmark Dataset | Sample Size | Precision | Recall | F1 / Exact Accuracy | Latency | Target Comparison |
|---|---:|---:|---:|---:|---:|---|
| Auditor Remark Multi-Label Classifier (`cap4`) | 12 docs / 19 labels | `90.00%` | `94.74%` | **F1 = `92.31%`** | `< 0.1s` | Passes `>= 90% F1` target |
| Substantive Accounting Policy Shift (`cap5`) | 14 YoY pairs (7+, 7-) | `100.00%` | `85.71%` | **F1 = `92.31%`** | `< 0.1s` | Passes `>= 85% F1` target |
| Ind AS 24 Structured RPT Extraction (`cap6`) | 6 items (Lakhs & Crores) | `100.00%` | `100.00%` | **Accuracy = `100.0%`** | `< 0.1s` | Passes `>= 90%` accuracy target |
| Skewed 1.5° Image-Only Scanned BS (`cap8`) | 8 Balance Sheet lines | `100.00%` | `100.00%` | **Exact = `100.0%` (`8/8`)** | `6.94s` | Passes `>= 95%` on controlled 200-DPI scan (partial on dense IL&FS scan) |
| Unseen 10-Industry E2E Pipeline (`cap9`) | 10 companies (20 PDFs) | `100.00%` | `100.00%` | **Entity/Sector = `100.0%`** | `< 20s` total | Passes zero-hardcoding & zero mis-association target |

---

## 3. Historical Chronological LOCO Backtest (`N = 10` Benchmark Excerpts)

- **Source Transparency:** Excerpt-backed (`documented_benchmark_excerpt`) due to absence of raw pre-event full PDFs in `data/historical_cases/` and `data/peer_companies/`.
- **Ablation Metrics (`threshold = 40.0`):**
  - Combined Weighted Model: `Precision = 1.000`, `Recall = 1.000`, `F1 = 1.000`, `FPR = 0.000`, `FNR = 0.000`, `ROC-AUC = 1.000` (`TP=4, FP=0, FN=0, TN=6`).
  - Mean Warning Lead Time (4 Distressed Pre-Event Cases): **`5.13 months`** (IL&FS `0.5m`, Reliance Capital `1.2m`, Jet Airways FY18 `8.2m`, DHFL `10.6m`).
- **Explicit Research Guardrail:** Results are exploratory case-study indicators of risk disclosure density—not calibrated fraud probabilities.
