# Failed Tests, Root Causes & Unresolved Discrepancy Log

This log documents every failure encountered during baseline validation and every remaining unresolved accuracy gap observed across authentic and independent held-out evaluations—without masking or altering acceptance criteria.

---

## A. Failures Caught and Repaired During Autonomous Loop

### 1. Cap 8 Baseline Failure: `0.00%` (`0/8`) on Skewed Image-Only Scanned Balance Sheet (`task-1287`)
- **Failure Observed:** `test_cap8_skewed_scanned_pdf_exact_numerical_accuracy` initially extracted `0 / 8` items (`mismatches: all 8 None`) even though RapidOCR recognized 100% of page characters cleanly.
- **Root Causes Diagnosed (`task-1303`, `task-1311`):**
  1. RapidOCR merged the entire table header row `"Particulars FY 2023-24 FY 2022-23"` into one bounding box `(50.7, 227.0)`. `_detect_columns_from_row()` matched only the first year token using the full box midpoint (`x=138.8` inside the label column), failing to map any numeric data columns at `x=309.4` and `x=429.5`.
  2. When Balance Sheet subheadings (`"Non-current liabilities"` / `"Current liabilities"`) were absent or omitted, explicit lines `"Long-term borrowings"` and `"Short-term borrowings"` fell out of `_match_canonical_field()` (causing a secondary `75%` partial state in `task-1318`).
  3. `_extract_word_boxes()` discarded OCR pages with fewer than `12` returned spans.
- **Fix Applied & Verified Outcome:** Updated [financial_extractor.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/financial_extractor.py) with multi-year substring interpolation + numeric-cluster column snapping (`body_clusters`), lowered OCR span floor (`>= 4`), and explicit `long-term`/`short-term borrowings` label matching. Re-run (`task-1340`) achieved **`8 / 8` (`100.0%`)** exact match.

### 2. Cap 3 Baseline Failure: Missed Weakened & Strengthened Cross-Vocabulary Disclosures (`task-1287`, `task-1318`)
- **Failure Observed:** `strengthened_disclosures` and `weakened_disclosures` returned `[]` when disclosures reworded risk terms (`"evaluating possible covenant delays"` -> `"defaulted on term loan repayment obligations causing material uncertainty"`; `"liquidity stress may impact"` -> `"expected to stabilize contingent upon restructuring"`).
- **Root Cause:** TF-IDF cosine threshold (`>= 0.28`) failed to pair heavily reworded sentences within the same domain risk topic, and `"liquidity stress"` was absent from `STRONG_RISK_TERMS_RE`.
- **Fix Applied & Verified Outcome:** Added domain topic bucketing (`_TOPIC_PATTERNS`), `"liquidity (?:crunch|stress)"`, and conditional softening rule `(curr_soft > prev_soft and (prev_strong >= 1 or prev_soft >= 1))` in [text_comparator.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/text_comparator.py). Re-run (`task-1329`) passed.

---

## B. Remaining Unresolved Edge-Case Errors & Real-World Shortfalls

The following edge cases remain unmasked and directly contribute to `PARTIAL` ratings or below-100% precision/recall metrics:

| ID | Capability | Dataset / Source | Exact Error Observed | Root Cause | Current Mitigation |
|---|---|---|---|---|---|
| **ERR-01** | Cap 4 (Auditor) | Held-out Doc `#0` (`unmodified`) | Predicted `{unmodified, ifc_weakness}` (`1 FP`) | Upper-case `"Did not identify any material weaknesses..."` missed negated lowercase anchor when `"did"` began a new standalone sentence without a subject. | Aggregate held-out F1 remains `92.31%` (`>= 90%`). Full regex subjectless negation pattern planned for next iteration. |
| **ERR-02** | Cap 4 (Auditor) | Held-out Doc `#1` (`qualified`, `disclaimer`) | Predicted `{qualified, key_audit_matters}` (`1 FP, 1 FN`) | `"unable to confirm recoverability"` triggered KAM (`recoverability of...`) instead of Disclaimer without explicit `"disclaimer of opinion"` / `"do not express an opinion"` wording. | Documented; SA 705 Disclaimers in Indian filings include statutory header wording (`do not express an opinion`), whereas informal prose fragments trigger KAM. |
| **ERR-03** | Cap 5 (Policy) | Held-out Pair `#3` (`silent_estimate`: `8.5% -> 6.8%`) | Predicted `False` (`1 FN`, Recall `85.71%`) | `ESTIMATE_NUM_RE` trailing word boundary (`\b`) fails when `%` sits inside punctuation tokens in certain sentence layouts without cue words (`revised`/`changed`). | Aggregate held-out F1 remains `92.31%` (`>= 85%`, `Precision = 100%`). |
| **ERR-04** | Cap 7 & 8 (Real-World Ratios / OCR) | IL&FS DB `Run #23` (`Report #25` & `#26`) | Only `12.5%` financial ratio coverage (`Current Ratio`, `Quick Ratio`, `D/E`, `ROE`, `Receivables Turnover` all `missing_data`) | Authentic IL&FS filings (`334p` digital + `192p` scanned) use Schedule III NBFC Division III Balance Sheet structure and complex group schedules where prior-year comparative BS/P&L table extraction fell below confidence gates. | `scoring_engine` marks `"financial_ratios"` in `insufficient_evidence_categories`, prevents false 0-risk dilution, and emits zero fabricated numbers. |
| **ERR-05** | Cap 7 & 8 (Real-World OCR) | Jet Airways DB `Run #24` (`Report #24`) | `Quick Ratio` suppressed (`status = insufficient_confidence`, coverage `83.3%` instead of `100%`) | Jet Airways FY 2018-19 scanned Assets page (`p.46`) contains degraded digit alignment across asset line totals that failed strict consistency identity verification (`Assets != sum` heuristic gate). | Intentionally suppressed from calculation rather than risking wrong `Quick Ratio`; analyst Evidence Viewer shows raw OCR image for manual confirmation. |
| **ERR-06** | Cap 10 (Backtesting) | `data/historical_cases/` & `data/peer_companies/` | Excerpt vectors used for 10 LOCO cases instead of full raw PDFs | Raw pre-event PDFs for IL&FS FY17, DHFL, Reliance Capital, Jet FY17, and 6 healthy peers are not yet populated on disk. | Reported transparently as `documented_benchmark_excerpt`; Jet Airways `#23/#24` isolated strictly as `post_distress_confirmation`. |
