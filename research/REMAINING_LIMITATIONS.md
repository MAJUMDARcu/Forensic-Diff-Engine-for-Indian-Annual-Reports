# Remaining Limitations & Future Engineering Roadmap

**Document Date:** 2026-12-10  
**Principle:** Report remaining capability gaps and missing data constraints openly rather than claiming universal real-world accuracy.

---

## 1. Data & Validation Limitations

1. **Limited On-Disk Real-World Historical Corpus:**
   - Only `Jet Airways (India) Limited` (`#23/#24`) and `IL&FS Limited` (`#25/#26`) full annual report PDFs exist locally in `data/annual_reports/`.
   - Authentic full PDF archives for **30+ companies across 10+ sectors (100+ annual reports)** — including DHFL, Reliance Capital, SBI, HDFC Bank, LIC, Reliance Industries, TCS, Infosys, Tata Steel, ITC, and Sun Pharma — are not bundled in the repository. Consequently, broad multi-sector extraction accuracy (`>= 95%`) is demonstrated on **controlled synthetic multi-layout PDFs** and live Jet/IL&FS runs rather than a 100-PDF empirical benchmark.
2. **Small Historical Backtest Cohort (`N = 10` Excerpts):**
   - Look-ahead-controlled LOCO backtesting relies on curated historical distress excerpts (`research/backtesting_results.md`) paired with peer profiles; full-PDF longitudinal backtesting across `FY-3 .. FY` requires sourcing official BSE/NSE filings locally.

---

## 2. Document Intelligence & Extraction Gaps

1. **Real-World Financial Data Coverage (`33.3%` on IL&FS `#25/#26`, `83.3%` on Jet Airways `#23/#24`):**
   - Even after unlocking IL&FS's Division III Balance Sheet (`p. 109`), scanned/mixed Profit & Loss lines (`net_profit` on `#26 p. 110`) and fragmented multi-page Cash Flow schedules (`#25 p. 123`) did not extract cleanly.
   - Creased/folded scan digits (e.g., Jet Airways FY19 Inventory `"44,111"`) rightly fail arithmetic confidence gates (`Quick Ratio: insufficient_confidence`) and require human confirmation in the HITL panel.
2. **Optional Heavyweight Document Engines Not Installed in Local `.venv`:**
   - `docling` and `paddleocr` are not installed in this Python 3.14 Windows virtual environment, and external `tesseract` CLI availability is external to Python packaging; all baseline extraction and recovery relies on `pymupdf`, `pymupdf4llm`, `pdfplumber`, OpenCV, and `rapidocr` (`PP-OCRv6`).
3. **Cloud / Local Multimodal AI Adapters:**
   - `OptionalMultimodalAIProvider` implements the explicit authorization flag, cost cap, untrusted-data boundary, and secret-free gate, while actual external cloud vendor transport (e.g., Vertex/Gemini SDK calls) is intentionally left unconfigured so baseline operation remains 100% air-gapped and free of paid API dependencies.

---

## 3. Analytical & Domain Scope Constraints

1. **Banking & Insurance Specialized Regulatory Forms:**
   - Specialized multi-page Reserve Bank of India (Form A / Form B / Basel III Pillar 3 schedules) and IRDAI Insurance (Form A-RA / B-RA / Solvency Ratio disclosures) differ structurally from Schedule III manufacturing statements. While sector thresholds and applicability masks prevent false ratios (`Current Ratio: not_applicable`, `Debt-to-Equity: not_applicable`), deep automated extraction of CAR/CRAR, GNPA/NNPA, and Solvency Ratios across multi-table schedules remains future work (assisted today via Knowledge Registry mappings and HITL editing).
2. **Heuristic Scoring Disclaimer:**
   - Overall composite scores (`0–100`) and category breakdowns measure detected warning signal concentration and severity; they are **not** calibrated statistical fraud probabilities and must be reviewed alongside source PDF page evidence.
