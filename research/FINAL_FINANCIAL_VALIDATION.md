# Final Financial Validation Report: Three-Stage Audit on Jet Airways (India) Limited

## 1. Executive Comparison: Before vs. Phase 2 vs. Phase 3

Comparing **Jet Airways (India) Limited** Standalone financial statements across **FY 2017-18 (`Report #23`, `5326170318.pdf`, pp. 91–93, Note 26 p. 120)** and **FY 2018-19 (`Report #24`, `Annual_report_for_FY_2018_19.pdf`, pp. 46–49 & Notes `pp. 51–101`)**:

| Validation Metric | Phase 1 Baseline (`Run #14`) | Phase 2 Repair (`Run #16`) | Phase 3 Document Intelligence (`Run #17`) |
|---|---:|---:|---:|
| **Financial Data Coverage** | `9/20` slots (corrupted) | `66.7%` (`4/6` applicable pairs) | **`83.3%`** (`5/6` applicable pairs; `Quick Ratio` FY19 guarded) |
| **Financial Extraction Confidence** | Unmeasured | `0.915` | **`0.920`** |
| **Overall Report Extraction Confidence** | `0.850` (unreliable) | `0.915` (pre-OCR note check) | **`0.803`** *(honestly reflects hybrid OCR pages)* |
| **Financial Ratios Score (`0–100`)** | `20.83` | `50.48` | **`61.25`** |
| **Related Party Score (`0–100`)** | `0.00` | `0.00` | **`28.60`** *(recovered Loans & Guarantees on scanned p. 90)* |
| **Financial Language Score (`0–100`)** | `48.30` | `48.30` | **`74.30`** *(recovered Borrowing Defaults `p. 71`)* |
| **Auditor Concerns Score (`0–100`)** | `100.0` | `100.0` | **`100.0`** |
| **Overall Composite Score (`0–100`)** | `35.37` | `39.82` | **`49.62`** *(`40–59: Moderate warning signals`)* |
| **Exact Metric Accuracy vs Verified Truth** | `0 / 20` reliable | `17 / 20` exact/guarded (`Receivables Turnover` FY19 FAIL at `35.57x`) | **`19 / 20`** exact/guarded (**`9/9` computable/applicable ratios at `0.00` error**; `Quick Ratio` FY19 quarantined) |

---

## 2. Final Metric-by-Metric Validation Table (`Run #17` vs Visually Verified Ground Truth)

| Ratio / Metric (Unit) | FY 2017-18 Truth | FY 2017-18 Extracted | FY 2018-19 Truth | FY 2018-19 Extracted | Confidence (`P` / `C`) | Status (`Run #17`) | Validation Result |
|---|---:|---:|---:|---:|---|---|---|
| **Current Ratio** (`x`) | `0.50x` | **`0.50x`** | `0.27x` | **`0.27x`** | `0.98 / 0.86` | `deteriorated` (`-46.0%`) | **PASS (`0.00` error)** |
| **Quick Ratio** (`x`) | `0.46x` | **`0.46x`** | `0.25x` | `None` *(Inventory crease)* | `0.98 / 0.40` | `insufficient_confidence` | **GUARDED PASS** *(Refused to fabricate damaged `'44,111'`)* |
| **Debt-to-Equity Ratio** (`x`) | `Neg. Equity` | `None` | `Neg. Equity` | `None` | `0.98 / 0.86` | `not_applicable` | **PASS** *(Critical Capital Erosion flag p. 46)* |
| **Interest Coverage Ratio** (`x`) | `0.09x` | **`0.09x`** | `-4.64x` | **`-4.64x`** | `0.98 / 0.86` | `deteriorated` (`-5,255.6%`) | **PASS (`0.00` error)** |
| **Operating Cash Flow** (`INR Cr`) | `1,697.64` | **`1,697.64`** | `1,833.83` | **`1,833.83`** | `0.98 / 0.86` | `stable` (`+8.0%`) | **PASS (`0.00` error)** |
| **Net Profit Margin** (`%`) | `-3.30%` | **`-3.30%`** | `-24.01%` | **`-24.01%`** | `0.98 / 0.86` | `deteriorated` (`-627.6%`) | **PASS (`0.00` error)** |
| **Return on Equity** (`%`) | `Neg. Equity` | `None` | `Neg. Equity` | `None` | `0.98 / 0.86` | `not_applicable` | **PASS** |
| **Receivables Turnover** (`x`) | `17.82x` | **`17.82x`** | `27.18x` | **`27.18x`** | `0.98 / 0.86` | `improved` (`+52.5%`) | **PASS (`0.00` error)** |
| **Inventory Turnover** (`x`) | `N/A (No COGS)` | `None` | `N/A (No COGS)` | `None` | `1.00 / 1.00` | `not_applicable` | **PASS** |
| **OCF to Net Profit Ratio** (`x`) | `Net Loss` | `None` | `Net Loss` | `None` | `0.98 / 0.86` | `not_applicable` | **PASS** |

---

## 3. Verified Accounting Consistency Checks on Run #17 (R24 `p. 46`)

- `assets_sum_identity`: **PASS** (`Non-current 5,194.67 + Current 5,918.62 = 11,113.29 == Total Assets 11,113.29`, `diff = 0.00`).
- `balance_sheet_identity`: **PASS** (`Equity -12,695.39 + Liabilities 23,808.68 = 11,113.29 == Total Assets 11,113.29`, `diff = 0.00`).
- `liabilities_sum_identity`: **PASS** (`Non-current 1,754.36 + Current 22,054.32 = 23,808.68 == Total Liabilities 23,808.68`, `diff = 0.00`).
- `current_liabilities_full_footing`: **PASS** (`22,054.32 == 22,054.32`, `diff = 0.00`).
- `current_assets_full_footing`: **CAUGHT SCAN DEFECT (`FAIL`, `diff = 400.00 Cr`)** — detected `5,518.62 vs 5,918.62` due to physically damaged leading `'4'` in `Inventories` (`4,111` / `14,111` vs true `44,111`), automatically isolating and quarantining `inventory` (`conf = 0.40`) without corrupting `Current Ratio` (`0.27x`) or `Receivables Turnover` (`27.18x`).

---

## 4. Remaining Limitations & Recommendations

1. **Physical Scan Damage Beyond Contrast/Resolution Recovery (`Inventories 44,111`):** When a scanner dropout physically removes strokes inside a digit across both high-res (380 DPI) and mid-res (300 DPI) passes, an automated OCR engine must never hallucinate missing strokes. Analysts can inspect the highlighted PDF page region and record an auditable manual override via `PATCH /api/v1/line-items/{id}/correct` while keeping the original OCR observation intact.
2. **Additional Authentic Indian Corporate Scans:** Within this workspace, authentic real-world PDFs on disk cover Jet Airways FY 2017-18 (`5326170318.pdf`) and FY 2018-19 (`Annual_report_for_FY_2018_19.pdf`), alongside demo HFC PDFs and three synthetic test layouts (skewed `1.8°` steel scan, mixed-content NBFC filing, digital aviation filing). Collecting and running historical filings for IL&FS, DHFL, and Reliance Capital would expand empirical cross-company layout validation further.
3. **Full-Report Latency on Scanned Filings:** Selective OpenCV + RapidOCR reconstruction across high-value scanned pages completes in `~157s` for a 101-page scan (while financial statements alone take `~43s`). GPU/DirectML ONNX execution or multiprocessing page workers would substantially reduce CPU ingestion latency in production.
