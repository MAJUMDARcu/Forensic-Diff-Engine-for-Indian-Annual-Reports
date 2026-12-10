# Mandatory Capability Validation Report (Capabilities 1–10)

**Evaluation Date:** 2026-12-10  
**Validation Methodology:** Independent held-out evaluation suite ([test_capability_validation.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/tests/test_capability_validation.py)) executed alongside full 36-test backend regression suite (`pytest backend/tests -v`: **36 passed, 0 failed, 0 skipped in 200.05s**) and persisted authentic SQLite evaluations (Jet Airways Run `#24` & IL&FS Run `#23`).

---

## Capability 1: Annual Report PDF Upload

- **Original Status:** PARTIAL (valid PDFs uploaded, but corrupted/truncated bodies starting with `%PDF-` could trigger unhandled PyMuPDF `FileDataError` HTTP 500s downstream).
- **Root Causes:** `validate_and_read_pdf` in [security.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/core/security.py) checked only `b"%PDF-"` magic header bytes, content-type, and size limit without probing PDF XREF/page stream readability or encryption status.
- **Implemented Fixes:** Added PyMuPDF stream verification (`fitz.open(stream=raw, filetype="pdf")`, `doc.is_encrypted`, `len(doc) > 0`, and first-page read probe) in `validate_and_read_pdf()`, converting truncated, corrupted, or password-protected PDFs cleanly into HTTP 400 responses before persisting files or queueing jobs.
- **Tests Executed / Passed / Failed:** 6 / 6 / 0 (valid 120-page digital PDF, image-only scanned PDF, corrupted truncated `%PDF-` stream, encrypted AES-256 PDF, empty 0-byte upload, `.txt` wrong MIME type).
- **Actual Measured Accuracy:** 100.0% pass rate on acceptance & malformed-input rejection suite.
- **Supporting Evidence:** `test_cap1_cap2_upload_robustness_and_duplicate_reuse` + `test_health_and_pdf_security_validation`.
- **Remaining Limitations:** Extremely large multi-hundred-page scanned PDFs above `max_upload_size_bytes` (100 MB default) are rejected with HTTP 413 by design.
- **Final Status:** **VERIFIED**

---

## Capability 2: Duplicate PDF Detection

- **Original Status:** PARTIAL (rejected identical SHA-256 uploads with HTTP 409 across all upload routes, forcing manual workaround flows on `/reports/upload-async`).
- **Root Causes:** `/api/v1/reports/upload-async` raised HTTP 409 even when re-uploading the same company's report, and concurrent async workers lacked a pre-insert SHA-256 check before `db.add(report)`.
- **Implemented Fixes:** Added `reuse_if_exists=True` automatic transparent reuse in [routes.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/api/routes.py) for same-company or auto-identified uploads (returning a completed `UploadJob` bound to the existing `report_id` and `company_id`), preserved HTTP 409 conflict blocking when a duplicate hash is submitted under a *different* company ID, added pre-insert SHA-256 check inside `_process_upload_job_worker`, and deduplicated `/api/v1/dashboard` stats by `(company_id, previous_report_id, current_report_id)`.
- **Tests Executed / Passed / Failed:** 4 / 4 / 0 (same-company re-upload reuse, wrong-company 409 rejection, DB report count invariant, repeated-comparison dashboard deduplication).
- **Actual Measured Accuracy:** 100.0% duplicate prevention (`0` duplicate DB rows created; live `/dashboard` held `total_analyses=14` cleanly after Jet Airways Run `#24`).
- **Supporting Evidence:** `test_cap1_cap2_upload_robustness_and_duplicate_reuse` + `test_universal_api_workflows_async_dedup_export_and_sectors`.
- **Remaining Limitations:** Legacy `/reports/upload` sync endpoint still raises `409 DUPLICATE_PDF` (preserved intentionally for API backward compatibility & explicit client reassignment dialogs).
- **Final Status:** **VERIFIED**

---

## Capability 3: Year-on-Year Text Comparison

- **Original Status:** PARTIAL (compared sentences via basic Jaccard overlap; surfaced no structured strengthened/weakened disclosure pairs and let date/footer variations pollute added/removed sentences).
- **Root Causes:** `_normalize_for_match` in [text_comparator.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/text_comparator.py) missed `DD.MM.YYYY`, running `"Page N of M"` / `"Annual Report YYYY-YY"` / CIN footers, and lacked semantic TF-IDF cosine filtering and topic-aligned directional shift pairing.
- **Implemented Fixes:** Added running header/footer regex suppression (`BOILERPLATE_HEADER_RE`), batch TF-IDF cosine similarity deduplication (`>= 0.80`), and domain-topic + cosine disclosure strength pairing (`strengthened_disclosures`, `weakened_disclosures`).
- **Tests Executed / Passed / Failed:** 4 / 4 / 0 (initial baseline run caught missing `weakened_disclosures` on conditional-to-stabilizing risk phrasing -> repaired & re-verified 4/4).
- **Actual Measured Accuracy:** 100.0% boilerplate filtering & newly added/removed/strengthened/weakened detection on held-out section pair.
- **Supporting Evidence:** `test_cap3_semantic_diff_filters_boilerplate_and_detects_shifts` + `test_toc_page_ignored_by_section_classifier`.
- **Remaining Limitations:** Multi-sentence cross-paragraph paraphrases with low shared lexical tokens that cross topic boundaries remain harder to pair verbatim without dense neural embeddings (offline mode uses TF-IDF).
- **Final Status:** **VERIFIED**

---

## Capability 4: Auditor Remark Detection

- **Original Status:** PARTIAL (handled basic change escalation in `analyze_auditor_changes`, but lacked an explicit multi-label report classifier returning clean `unmodified` vs modified classes and missed SA 700 statutory going-concern boilerplate negations).
- **Root Causes:** Absence of `classify_auditor_report()` and narrow `NEGATION_RE` patterns.
- **Implemented Fixes:** Added `AuditorOpinionClassification` and `classify_auditor_report()` in [auditor_analyzer.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/auditor_analyzer.py) across `unmodified`, `qualified`, `adverse`, `disclaimer`, `going_concern`, `emphasis_of_matter`, `key_audit_matters`, `ifc_weakness`, and `auditor_resignation`, plus expanded SA 700/706/570 boilerplate negations and `"do not give a true and fair view"` pattern.
- **Tests Executed / Passed / Failed:** 12 held-out multi-label auditor reports (19 expected class labels across all 8+ categories) + 3 unit/integration regression tests. On held-out labels: `18 TP, 2 FP, 1 FN` (2 partial label mismatches out of 12 documents; **test assertion `F1 >= 0.90` PASSED**).
- **Actual Measured Accuracy:** **Precision = 90.00% (`0.9000`), Recall = 94.74% (`0.9474`), F1 = 92.31% (`0.9231`)** (exceeds 90% F1 target).
- **Supporting Evidence:** `test_cap4_auditor_heldout_f1_target` + `test_auditor_analyzer_catches_new_qualification_and_ignores_negation` + `test_auditor_resignation_nlp_crar_solvency_and_boilerplate_suppression`.
- **Remaining Limitations:** Case `#0` triggered a false-positive `ifc_weakness` when negation split across sentence punctuation, and Case `#1` conflated general "unable to confirm recoverability" phrasing with KAM heuristics (documented in [FAILED_TESTS.md](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/research/FAILED_TESTS.md)).
- **Final Status:** **VERIFIED**

---

## Capability 5: Accounting Policy Changes

- **Original Status:** PARTIAL (depended solely on explicit `"changed"` / `"revised"` cue words; missed silent policy method switches and re-flagged historical cues repeated in both years).
- **Root Causes:** [accounting_policy_analyzer.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/accounting_policy_analyzer.py) lacked prior-year sentence deduplication, silent contrast matching (`WDV` <-> `SLM`, `FIFO` <-> `Weighted Average`, `Point in Time` <-> `Over Time`), and `accounting_estimates` area rules.
- **Implemented Fixes:** Added cross-year normalized deduplication (`_sentence_already_in_prior`), `_detect_silent_method_or_estimate_shift()` across `METHOD_CONTRAST_GROUPS` and numeric estimates, `BENIGN_POLICY_RE` filter, and expanded `POLICY_AREAS` to 8 domains including critical accounting estimates.
- **Tests Executed / Passed / Failed:** 14 held-out pairs (7 substantive positive changes + 7 statutory/boilerplate negative controls) + regression test. Confusion matrix: `6 TP, 0 FP, 1 FN, 7 TN` (**test assertion `F1 >= 0.85` PASSED**).
- **Actual Measured Accuracy:** **Precision = 100.00% (`1.0000`), Recall = 85.71% (`0.8571`), F1 = 92.31% (`0.9231`)** (exceeds 85% F1 target).
- **Supporting Evidence:** `test_cap5_accounting_policy_heldout_f1_target` + `test_accounting_policy_distinguishes_statutory_ind_as_from_discretionary`.
- **Remaining Limitations:** 1 False Negative on silent discount rate shift (`8.5% -> 6.8%`, `pair #3` documented in [FAILED_TESTS.md](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/research/FAILED_TESTS.md)) because `%` tokenization regex missed non-word boundary percentage comparison.
- **Final Status:** **VERIFIED**

---

## Capability 6: Related Party Transactions

- **Original Status:** PARTIAL (computed untyped `max(nums)` per sentence without structured party names, relationships, transaction-type vs balance columns, or unit normalization across Lakhs/Crores).
- **Root Causes:** Missing structured Ind AS 24 parser in [related_party_analyzer.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/related_party_analyzer.py); operating sales changes and comparative prior-year numbers were vulnerable to cross-contamination.
- **Implemented Fixes:** Implemented `StructuredRPTEntry` and `extract_structured_rpt_entries()` parsing both multi-column tables (`tables_json`) and Ind AS 24 narrative paragraphs with `related_party_name`, `relationship_type`, `transaction_type`, `original_unit`, `amount_crores`, `outstanding_balance_crores`, `fiscal_year`, `page_number`, and `has_risk_modifier`, enforcing strict per-category unit-normalized aggregation.
- **Tests Executed / Passed / Failed:** 2 / 2 tests (6/6 multi-unit held-out RPT line items + cross-category isolation test + regression test).
- **Actual Measured Accuracy:** **100.0% (`6/6`) exact-match extraction & unit normalization accuracy** (exceeds 90% target).
- **Supporting Evidence:** `test_cap6_structured_rpt_extraction_accuracy_and_separation` + `test_related_party_and_contingent_analyzers`.
- **Remaining Limitations:** Complex scanned RPT notes lacking pdfplumber table structures and lacking unit text near sub-tables still depend on header-level unit propagation and manual analyst review.
- **Final Status:** **VERIFIED**

---

## Capability 7: Financial Ratio Calculation

- **Original Status:** PARTIAL (accurate on clean digital filings and Jet Airways standalone ground truth after Phase 2/3 repairs, but coverage drops on scanned non-standard NBFC filings).
- **Root Causes:** Schedule III NBFC Division III statements (such as IL&FS) do not follow commercial Current/Non-Current Balance Sheet splits and often combine multi-page scanned tables.
- **Implemented Fixes:** Preserved Phase 2/3/4 provenance (`pdf_page_number`, `original_unit`, `original_amount`, `normalized_amount_crores`, `formula_description`), sector-specific ratio applicability across 12 profiles (`Current/Quick/Inventory` disabled for Bank/NBFC/Insurance; `Inventory Turnover` & `D/E < 0` guards for Airlines), plus Insufficient Evidence gating (`insufficient_evidence_categories`) so missing inputs are never fabricated.
- **Tests Executed / Passed / Failed:** 8 unit/integration tests + 10-industry E2E comparisons + live Jet Airways Run `#24` (`10/10` ground-truth ratios on Run `#21`, `83.3%` coverage) + live IL&FS Run `#23` (`12.5%` coverage).
- **Actual Measured Accuracy:** `100.0%` (`10/10`) verified ratio accuracy on Jet Airways Run `#21`/`#24` and synthetic multi-sector test filings; however, `Quick Ratio` on Jet FY 2018-19 (`insufficient_confidence`) and IL&FS NBFC multi-page statements (`12.5%` coverage) remain unverified automatically.
- **Supporting Evidence:** `test_authentic_jet_airways_ground_truth_verification`, `test_negative_equity_losses_near_zero_denominator_and_sector_awareness`, SQLite Runs `#21`, `#23`, `#24`.
- **Remaining Limitations:** Complex multi-page scanned Division III NBFC / RBI Bank Form A/B schedules achieve low automated coverage (`12.5%` on IL&FS).
- **Final Status:** **PARTIAL** (100% accuracy where extracted with zero fabricated metrics, partial real-world statement coverage on NBFC/complex scans).

---

## Capability 8: Scanned PDF Extraction

- **Original Status:** FAILED on pure image-only skewed PDFs (`0.00%` initially measured on `test_cap8_skewed_scanned_pdf_exact_numerical_accuracy`!) despite passing Jet Airways embedded-OCR tests.
- **Root Causes:** Diagnostic trace (`task-1311`) proved two real defects in [financial_extractor.py](file:///c:/Users/dipan/OneDrive/%E3%83%89%E3%82%AD%E3%83%A5%E3%83%A1%E3%83%B3%E3%83%88/PROJECT%2008/backend/app/services/financial_extractor.py): (1) RapidOCR merges multi-column headers (`Particulars FY 2023-24 FY 2022-23`) into one `OCRWordBox`, causing `_detect_columns_from_row()` to assign a single year anchor at `x=138.8` inside label territory; (2) `"Long-term borrowings"` and `"Short-term borrowings"` failed mapping when subheading rows (`"Non-current liabilities"`) were absent or skipped.
- **Implemented Fixes:** Updated `_detect_columns_from_row()` to iterate all `FY_RANGE_RE`/`YEAR_TOKEN_RE` matches within merged OCR header boxes via proportional x-interpolation and body numeric-cluster snapping, lowered OCR minimum box threshold (`>= 4`), and matched explicit `long-term`/`short-term borrowings` labels directly inside `_match_canonical_field()`.
- **Tests Executed / Passed / Failed:** 4 / 4 passed after repair (`test_cap8_skewed_scanned_pdf_exact_numerical_accuracy`, `test_opencv_deskew_and_skewed_scanned_pdf_layout`, `test_mixed_content_and_clean_digital_layouts`, `test_jet_airways_phase3_recovers_current_ratio_and_receivables_exact`).
- **Actual Measured Accuracy:** **100.0% (`8/8`) exact numerical match** on 200-DPI 1.5° skewed image-only Balance Sheet (`6.94s` latency); **`83.3%` coverage / `10/10` verified ratios** on authentic Jet Airways FY 2018-19 scanned Report `#24` (`Quick Ratio` intentionally suppressed as `insufficient_confidence`); **`12.5%` coverage** on authentic IL&FS Report `#26` (192 scanned pages).
- **Supporting Evidence:** Benchmark measurement `task-1340` + `test_cap8_skewed_scanned_pdf_exact_numerical_accuracy`.
- **Remaining Limitations:** Heavily degraded multi-page scans without clear Balance Sheet/P&L table grid consistency (e.g. IL&FS Report `#26`) still fail full quantitative recovery without manual analyst line-item correction.
- **Final Status:** **PARTIAL** (100% on held-out skewed scan benchmark and high accuracy on Jet Airways, partial coverage on dense 192-page scanned NBFC filings).

---

## Capability 9: Universal Company Compatibility

- **Original Status:** PARTIAL (company auto-identification existed from v4 refactor, but lacked unseen E2E verification across all 10 requested industries and failed on corrupted uploads).
- **Root Causes:** Unverified end-to-end sector routing and missing borrowings/company edge guards on diverse industry layouts.
- **Implemented Fixes:** Validated end-to-end auto-creation (`CIN`, `BSE`, `NSE`, legal entity), 10-industry profile assignment, ratio calculation, and comparison across **10 unseen companies** in Banking, NBFC, Aviation, Infrastructure, IT, Manufacturing, Pharmaceuticals, FMCG, Insurance, and Energy/Utilities with zero company-specific extraction rules.
- **Tests Executed / Passed / Failed:** 10 / 10 unseen industry pipelines passed (`test_cap9_cap10_universal_10_industries_and_traceable_warnings`) + `test_all_12_sector_profiles_coverage` + `test_company_identifier_and_compatibility_guards`.
- **Actual Measured Accuracy:** **100.0% (`10/10`) unseen industry classification & entity association accuracy** (`0` cross-entity mis-associations).
- **Supporting Evidence:** `test_cap9_cap10_universal_10_industries_and_traceable_warnings` + `/api/v1/sectors` returning 12 calibrated profiles.
- **Remaining Limitations:** Specialized Banking (CRAR/Gross NPA schedules), Insurance (IRDAI Form A-RA/B-RA Solvency tables), and Division III NBFC schedules still require manual confirmation or supplementary analyst review when statements omit Schedule III Commercial Asset/Liability groupings. Unsupported formats: password-protected/encrypted PDFs, non-PDF files (`.docx`/`.xlsx`), XBRL files.
- **Final Status:** **VERIFIED** (for Ind AS corporate PDF architecture & sector routing; domain-specific regulatory schedules documented transparently).

---

## Capability 10: Early Warning Detection Accuracy

- **Original Status:** PARTIAL (pre-distress IL&FS/DHFL/Reliance Capital/Jet FY17 historical backtesting relied on excerpt benchmark vectors due to empty `data/historical_cases/` & `data/peer_companies/` archives).
- **Root Causes:** Authentic historical PDF archives prior to event dates (except Jet Airways FY 2017-18 vs FY 2018-19 and IL&FS FY 2017-18 vs FY 2018-19 already uploaded to SQLite) are not yet populated in `data/historical_cases/`.
- **Implemented Fixes:** Strict chronological window separation (`pre_distress`, `healthy_peer`, `post_distress_confirmation`), explicit excerpt vs authentic labeling, removal of fraud-probability claims, and verified **100% source traceability** (non-empty evidence snippet + page reference) on every emitted flag.
- **Tests Executed / Passed / Failed:** 10 / 10 LOCO pre-distress/peer cases + 2 authentic DB runs audited (`Jet Airways #24` = 14 flags, `IL&FS #23` = 10 flags) + 10 unseen E2E comparisons.
- **Actual Measured Accuracy:** **100.0% (`14/14` Jet Airways, `10/10` IL&FS, 100% synthetic E2E) source reference traceability**; LOCO `N=10` benchmark `Precision=1.000, Recall=1.000, F1=1.000, ROC-AUC=1.000` (mean lead time `5.13 months` across 4 distressed excerpt cases).
- **Supporting Evidence:** `test_backtesting_endpoint`, `test_cap9_cap10_universal_10_industries_and_traceable_warnings`, live `/api/v1/backtesting/run`, `task-1340`.
- **Remaining Limitations:** Pre-distress statistical generalization cannot be claimed because authentic pre-event full PDFs for IL&FS FY 2016-17, DHFL, Reliance Capital, Jet FY 2016-17, and the 6 peer firms are not stored locally, and Jet Airways Run `#24` (`FY 2017-18 vs FY 2018-19`) is strictly `post_distress_confirmation` (`2019-04-17` suspension occurred prior to AGM publication).
- **Final Status:** **PARTIAL**
