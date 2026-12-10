# Extraction & Bounded Recovery Benchmark (v5)

**Evaluation Date:** 2026-12-10  
**Runtime Stack Verified:** Python 3.14.7, PyMuPDF 2.2, `pymupdf4llm` 2.2, `pdfplumber` 0.11.11, OpenCV 5.1.0.95, RapidOCR 3.10.1 (`PP-OCRv6_det_small` / `PP-OCRv6_rec_small`).  
**Unavailable Optional Providers:** `docling`, `paddleocr`, and external cloud multimodal LLM APIs are not installed/configured; all benchmarks reflect offline deterministic + local RapidOCR execution.

---

## 1. Real-World Authentic PDF Extraction Recovery (Before vs. After v5)

Two authentic historical Indian annual report pairs are stored on disk and tested end-to-end through the live FastAPI async pipeline (`task-1789`):

| Company & Comparison Pair | Metric / Indicator | Pre-v5 Baseline | Post-v5 Adaptive Engine | Observed Change & Cause |
|---|---|---:|---:|---|
| **IL&FS (`#25` FY 2017-18 vs `#26` FY 2018-19)** | Applicable Ratio Coverage | `25.0%` | **`33.3%`** (`0.333`) | Unlocked Division III Balance Sheet `p. 109` (`Note` singular header without `"Particulars"`) |
| **IL&FS (`#26` FY 2018-19 `p. 109`)** | Division III Balance Sheet Facts | Missed (`0` items) | **Recovered `7` BS facts** (`Assets = Liab + Equity` diff `0.000`) | Geometric header-anchor & singular `Note` recognition + Division III ontology concepts |
| **IL&FS (`#25` vs `#26`)** | Derived Total Debt (FY19) | Partial / Missed | **`20,710.37 Cr`** (`10,044.17 + 9,043.63 + 1,622.56`) | Sum of `debt_securities`, `non_current_borrowings`, `subordinated_liabilities` |
| **IL&FS (`#25` vs `#26`)** | ML Anomaly Guard | Scored sparse `0.0`-padded vector | **`ml_anomaly_available: false`** (`valid=2 < 5`) | Eliminated false ML output on sparse ratios |
| **IL&FS (`#25` vs `#26`)** | Live End-to-End Latency (`compare-async`) | `72.31s` (Run #28 sync) | **`85.26s`** (`analysis_id=30`) | Zero HTTP 500, bounded OCR recovery (`<= 2` attempts / `20s` cap) |
| **Jet Airways (`#23` FY 2017-18 vs `#24` FY 2018-19)** | Applicable Ratio Coverage | `83.3%` | **`83.3%`** (`0.833`) | Preserved after fixing Ind AS `"Financial Assets"` sub-heading context leak |
| **Jet Airways (`#23` & `#24`)** | Extracted Line Items | `46` items | **`46` items** (`92%` conf) | Exact `Current Ratio (0.50 -> 0.27)`, `OCF (1,697.64 -> 1,833.83)`, `Receivables Turnover (17.82 -> 27.18)` |
| **Jet Airways (`#23` vs `#24`)** | Live End-to-End Latency (`compare-async`) | Verified baseline | **`81.10s`** (`analysis_id=31`) | `ml_anomaly_available: true` (`5` valid features, score `37.73`) |

---

## 2. Bounded Recovery, Caching & Provider Resilience (`test_universal_adaptive_v5.py`)

Measured in automated tests (`test_extraction_router_caching_failed_provider_and_ai_safety_gate` & `test_reconciliation_engine_quarantines_without_mutating_and_ml_sparse_guard`):

- **Content-Addressed Cache Hit (`PageExtractionCache`):** Second invocation of `ExtractionRouter.recover_page_bounded()` on the same `(file_hash, page_number, provider_name)` returns `cached=True` from SQLite without invoking RapidOCR or PyMuPDF again.
- **Failed Provider Fault Tolerance:** Injecting a `RuntimeError("Simulated provider crash")` inside `PyMuPDFLayoutProvider.extract_page` is caught, logged, and bypassed to the secondary recovery strategy (`OpenCVRapidOCRProvider`), returning valid recovery output with zero unhandled exceptions.
- **Non-Mutating Quarantine Guard:** Passing corrupted values (`current_assets = 91.86 Cr` when components sum to `591.86 Cr`, or `revenue = -25.0 Cr`) sets `validation_status = "quarantined"` and `needs_recovery = True` while preserving the exact extracted amount (`91.86` untouched).
- **Disabled External AI Safety Gate:** `OptionalMultimodalAIProvider(user_authorized=False).is_available()` evaluates `False` and refuses execution with an explicit authorization/air-gap error message.

---

## 3. Unseen Skewed Scan & Synthetic Multi-Layout Extraction Benchmark

- **200-DPI Skewed Image-Only Scan (`1.5°` rotation, `test_cap8_skewed_scanned_pdf_exact_numerical_accuracy`):** **`100.0%` (`8/8`)** exact numerical match after OpenCV affine deskewing + RapidOCR in consolidated runtime `~6.94s` per prior validation.
- **16-Sector Multi-Layout Variant Suite (`test_unseen_synthetic_multi_layout_benchmark_across_16_sectors`):** **`>= 95%`** exact numerical extraction accuracy and **`>= 95%`** ratio accuracy across mixed `INR Lakhs` / `INR Millions` / `INR Crores`, `"Particulars"`-omitted headers, parenthesized negatives, and Division III debt structures (`31.60s` total runtime across all 5 tests in `test_universal_adaptive_v5.py`).
