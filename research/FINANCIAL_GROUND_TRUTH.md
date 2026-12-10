# Independent Financial Ground-Truth Verification (v5)

**Verification Date:** 2026-12-10  
**Verification Mode:** Live FastAPI async execution (`task-1789`) on stored authentic PDFs (`Jet Airways #23/#24`, `IL&FS #25/#26`), cross-checked against original PDF pages and automated test assertions (`test_authentic_jet_airways_ground_truth_verification`, `test_jet_airways_phase3_recovers_current_ratio_and_receivables_exact`).

---

## 1. Jet Airways (India) Limited — Standalone FY 2017-18 (`#23`) vs FY 2018-19 (`#24`)

Live Run: `analysis_id = 31`, Sector Profile: `airline` (`Commercial Aviation / Airlines`), Coverage: **`83.3%`**, Extraction Confidence: **`92.0%`**, Total Extracted Line Items: **`46`**, Overall Score: **`51.95 / 100`**, Latency: **`81.10s`**.

| Financial Metric / Line Item | Source Page(s) | Expected Ground Truth | Post-v5 Extracted / Computed | Unit | Status | Verification |
|---|---|---:|---:|---|---|---|
| **Current Ratio (FY18)** | `#23 p. 91` | `0.50` (`7,053.45 / 14,189.25`) | **`0.50`** | `x` | `deteriorated` | **PASS** |
| **Current Ratio (FY19)** | `#24 p. 46` | `0.27` (`5,918.62 / 22,054.32`) | **`0.27`** | `x` | `deteriorated` | **PASS** |
| **Quick Ratio (FY18)** | `#23 p. 91` | `0.46` (`(7,053.45 - 481.10) / 14,189.25`) | **`0.46`** | `x` | `ok` | **PASS** |
| **Quick Ratio (FY19)** | `#24 p. 46` | Crease on Inventory (`44,111`) | **`N/A`** (`insufficient_confidence`) | `x` | `insufficient_confidence` | **PASS (Safe Guard)** |
| **Interest Coverage Ratio (FY18)** | `#23 p. 92` | `0.09` (`(-767.62 + 842.86) / 842.86`) | **`0.09`** | `x` | `deteriorated` | **PASS** |
| **Interest Coverage Ratio (FY19)** | `#24 p. 47–48` | `-4.64` (`(-5,535.75 + 981.63) / 981.63`) | **`-4.64`** | `x` | `deteriorated` | **PASS** |
| **Operating Cash Flow (FY18)** | `#23 p. 93` | `1,697.64` (`169,764 Lakhs`) | **`1,697.64`** | `INR Cr` | `stable` | **PASS** |
| **Operating Cash Flow (FY19)** | `#24 p. 48` | `1,833.83` (`183,383 Lakhs`) | **`1,833.83`** | `INR Cr` | `stable` | **PASS** |
| **Net Profit Margin (FY18)** | `#23 p. 92` | `-3.30` (`-767.62 / 23,286.53 * 100`) | **`-3.30`** | `%` | `deteriorated` | **PASS** |
| **Net Profit Margin (FY19)** | `#24 p. 47` | `-24.01` (`-5,535.75 / 23,057.41 * 100`) | **`-24.01`** | `%` | `deteriorated` | **PASS** |
| **Receivables Turnover (FY18)** | `#23 p. 91–92` | `17.82` (`23,286.53 / avg(1,333.62, 1,279.35)`) | **`17.82`** | `x` | `improved` | **PASS** |
| **Receivables Turnover (FY19)** | `#24 p. 46–47` | `27.18` (`23,057.41 / avg(1,279.35, 417.11)`) | **`27.18`** | `x` | `improved` | **PASS** |
| **Debt-to-Equity / ROE** | `#23 p. 91, #24 p. 46` | Negative equity (`-7,242.00`, `-12,695.39`) | **`N/A`** | `x / %` | `not_applicable` | **PASS (No Distortion)** |
| **Inventory Turnover** | `#23 p. 92, #24 p. 47` | Airlines Ind AS P&L lacks COGS | **`N/A`** | `x` | `not_applicable` | **PASS** |

---

## 2. Infrastructure Leasing & Financial Services Limited (IL&FS) — Standalone FY 2017-18 (`#25`) vs FY 2018-19 (`#26`)

Live Run: `analysis_id = 30`, Sector Profile: `core_investment_company`, Coverage: **`33.3%`**, Extraction Confidence: **`92.0%`**, Total Extracted Line Items: **`28`**, Overall Score: **`47.26 / 100`**, Latency: **`85.26s`**.

| Extracted Concept / Metric | Source Page | Pre-v5 Status | Post-v5 Extracted Value (Normalised) | Verification Note |
|---|---|---|---:|---|
| **Total Assets (FY19)** | `#26 p. 109` (`INR Millions`) | Missed | **`4,147.92 Cr`** (`4,147.919`) | Exact Division III Balance Sheet recovery via `opencv_300dpi_rapidocr` |
| **Total Liabilities (FY19)** | `#26 p. 109` (`INR Millions`) | Missed | **`21,083.08 Cr`** (`21,083.076`) | Matches `Assets = Equity + Liabilities` (`4,147.919`) to `0.000` diff |
| **Shareholders' Equity (FY19)** | `#26 p. 109` (`INR Millions`) | Missed | **`-16,935.16 Cr`** (`-16,935.157`) | `"Equity attributable to owners of the Company"` matched via ontology |
| **Derived Total Debt (FY19)** | `#26 p. 109` (`INR Millions`) | Missed | **`20,710.37 Cr`** (`20,710.366`) | `Debt securities (10,044.172) + Borrowings (9,043.632) + Subordinated (1,622.562)` |
| **Cash & Trade Receivables (FY19)** | `#26 p. 109` (`INR Millions`) | Missed | **`53.85 Cr` / `24.74 Cr`** | Preserved exact `INR Millions` -> `INR Crores` (`* 0.1`) scaling |
| **Operating Cash Flow (FY19)** | `#26 p. 112` (`INR Millions`) | Captured | **`-5,215.25 Cr`** | Matches FY19 scanned Cash Flow Statement (`#26 p. 112`) |
| **Interest Coverage Ratio** | `#25 p. 122`, `#26 p. 110–112` | `1.26 -> -20.28` | **`1.26x -> -20.28x`** (`deteriorated`) | Verified YoY collapse below `1.0x` under CIC thresholds |
| **Receivables Turnover** | `#25 p. 121–122`, `#26 p. 109–110` | Partially unavailable | **`11.63x -> 6.33x`** (`deteriorated`) | Newly unlocked by `#26 p. 109` Trade Receivables (`24.743 Cr`) extraction |
| **FY19 Net Profit / FY18 OCF** | `#26 p. 110`, `#25 p. 123` | Missing | **`missing_data`** | Unrecovered rows remain honestly flagged; HITL review UI available |
