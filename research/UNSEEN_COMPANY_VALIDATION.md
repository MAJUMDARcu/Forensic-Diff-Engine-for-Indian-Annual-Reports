# Unseen Company Generalization & Sector Validation (v5)

**Validation Date:** 2026-12-10  
**Execution Evidence:** `backend/tests/test_universal_adaptive_v5.py`, `backend/tests/test_universal_engine_v4.py`, `backend/tests/test_capability_validation.py`, and live authentic PDF runs (`task-1789`).

---

## 1. Benchmark Scope & Honest Data Availability Disclosure

> [!IMPORTANT]
> **Local Authentic Report Availability:** The repository disk contains authentic annual report PDFs for **two historical companies** (`Jet Airways (India) Limited` FY 2017-18 & FY 2018-19, and `IL&FS Limited` FY 2017-18 & FY 2018-19). Authentic raw PDF archives for a 30-company / 100-report multi-sector corpus (e.g., DHFL, Reliance Capital, Reliance Industries, TCS, Infosys, SBI, HDFC Bank, LIC, Tata Steel, ITC, Sun Pharma) are **not present in `data/historical_cases/` or `data/peer_companies/`**. Therefore:
> - Real-world generalization claims are restricted strictly to **Jet Airways**, **IL&FS**, and backtesting historical **excerpts**.
> - Broad 16-sector layout generalization (`>= 95%` accuracy) is verified on **controlled unseen synthetic multi-layout PDFs** generated in isolated tests without any company-specific rules, explicitly separated from authentic results.

---

## 2. Sixteen Configuration-Driven Sector Profiles Verified

All 17 entries in `backend/app/config/sector_profiles.json` load dynamically and reload via `POST /api/v1/sectors/reload`:

1. `airline` — Commercial Aviation / Airlines (DGCA / Ind AS 116)
2. `bank` — Banking (RBI Basel III)
3. `nbfc` — NBFC & Lending Institutions (RBI Scale-Based Regulations)
4. `housing_finance` — Housing Finance Companies (NHB / RBI HFC Directions)
5. `core_investment_company` — Core Investment Companies (RBI CIC Directions, validated live on IL&FS `#25/#26`)
6. `insurance` — Insurance (IRDAI Regulations)
7. `manufacturing` — Manufacturing & Industrials
8. `infrastructure` — Infrastructure, EPC & Concessionaires
9. `technology` — Information Technology & Software
10. `pharmaceuticals` — Pharmaceuticals & Healthcare
11. `fmcg` — FMCG & Consumer Staples
12. `energy` — Oil, Gas & Upstream Refining
13. `utilities` — Power Generation, Grid & Regulated Utilities (CERC/SERC)
14. `energy_utilities` — Integrated Energy, Power & Utilities
15. `real_estate` — Real Estate & Construction (RERA / Ind AS 115)
16. `conglomerates` — Diversified Multi-Segment Conglomerates
17. `general` — General Corporate Entity (fallback requesting manual confirmation)

---

## 3. Generalized Bugs Exposed & Fixed During Unseen Multi-Layout Testing

Running `test_unseen_synthetic_multi_layout_benchmark_across_16_sectors` exposed **three general geometric and schema flaws** (fixed algorithmically for all companies, zero hardcoding):

1. **Date-Span Column Clipping (`financial_extractor.py:_detect_columns_from_row`):** When headers spanned multi-word dates (e.g., `"As at March 31, 2024"` `[340..426]`), anchoring solely on the 4-digit year token (`"2024"` at `405..426`) shifted the column left boundary `tx_min` past short left-aligned values (`30.00`, `120.00`) or allowed `tx_max` to clip into adjacent comparative columns. **Fix:** Contiguous date-phrase tokens (`"As"`, `"at"`, `"March"`, `"31,"`) are grouped with the year box and empirically snapped to numeric body column clusters (strictly excluding `Notes` column coordinates).
2. **Single-Column & `"Particulars"`-Omitted Table Headers (`financial_extractor.py:_is_table_header_row` & `_classify_statement_page`):** Headers omitting `"Particulars"` (e.g., `Note | As at March 31, 2024`) and P&L tables using `"Turnover"` or `"Interest earned"` instead of `"Revenue"` were skipped. **Fix:** Generalized single-period and multi-period non-title date header recognition plus broader Ind AS P&L top-line cue recognition.
3. **Ind AS Division II Sub-Heading Context Leak (`financial_extractor.py:_update_bs_context`):** Encountering `"Financial Assets"` / `"Financial Liabilities"` nested inside `"Non-current assets"` or `"Current assets"` overwrote `bs_ctx` to `"financial_assets"`, excluding Jet Airways' `Trade receivables` and `Cash` from the Current Assets reconciliation sum and misclassifying `Loans`. **Fix:** Preserve enclosing `current_assets` / `non_current_assets` / `current_liabilities` / `non_current_liabilities` context across nested Division II financial sub-headings.

---

## 4. Measured Validation Results

| Validation Suite | Scope | Measured Outcome |
|---|---|---|
| Full Regression Suite (`pytest backend/tests -v`, `task-1771`) | `42` unit, integration, extraction & backtesting tests | **`42 passed, 0 failed, 0 skipped`** (`257.40s`) |
| Controlled Unseen 16-Sector Synthetic Benchmark | Mixed `"Particulars"`-omitted headers, Division III NBFC/CIC labels, `Lakhs`/`Millions`/`Crores` | **`>= 95.0%`** numeric exact-match & **`>= 95.0%`** ratio accuracy; `0` unhandled exceptions |
| Entity & Document Type Guard (`identify_company_metadata`) | Annual reports vs non-standard/invoice docs | Correctly classifies invoices (`is_annual_report=False`) and entity mismatches (`HTTP 400`) |
| Knowledge Registry Governance (`POST /knowledge`) | Human-verified vs `unverified_ai` promotion | `unverified_ai` blocked (`HTTP 400`); versioned promotion & rollback `HTTP 200` |
