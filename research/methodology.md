# Research Methodology: Forensic Diff Engine for Indian Annual Reports

## 1. Central Hypothesis & Scope

**Hypothesis:** Meaningful financial, governance, and linguistic warning signals often appear in consecutive annual reports of Indian listed companies prior to major corporate distress, debt defaults, or governance interventions.

This tool is an **investigative early-warning research system**, not a fraud detector. Consistent with Indian statutory auditing and forensic accounting standards (SA 240, SA 570, SA 700/705/706, Companies Act 2013, SEBI LODR Regulations 2015, and Ind AS), the engine explicitly distinguishes between four distinct phenomena:

1. **Financial Distress:** Liquidity crunches, eroding interest coverage, negative operating cash flow, rising leverage, and going-concern pressures.
2. **Governance Deterioration:** Audit committee or independent director churn, delayed disclosures, promoter pledges/related-party concentration, and internal financial control (IFC) weaknesses.
3. **Accounting Irregularities / Policy Shifts:** Aggressive revenue recognition, frequent changes in depreciation/valuation estimates, or off-balance-sheet contingent exposures—distinguished from mandatory regulatory transitions (such as Ind AS 115 in FY 2018–19 and Ind AS 116 in FY 2019–20).
4. **Proven Fraud:** Adjudicated misconduct established by regulatory orders (SEBI, RBI, SFIO, NCLT) or forensic audits—never inferred automatically from annual report text or composite scores alone.

---

## 2. Document Processing & Extraction Quality Integrity

Indian annual reports frequently span 150–400 pages with multi-column MD&A layouts, embedded tables, standalone vs. consolidated statements, and occasional scanned annexures (e.g., MGT-9, Secretarial Audit Reports, or legacy filings).

To prevent PDF parsing artifacts from masquerading as forensic changes:
- **Multi-Stage Extraction:** Primary text/layout extraction via PyMuPDF (`fitz`), structured table extraction via `pdfplumber`, and OCR fallback via `RapidOCR` (or optional Tesseract when installed) for image-heavy pages.
- **Page-Level Quality Scoring:** Every page is scored on character density, printable-ASCII/Unicode ratio, CID/garbled font ratio, and table parse integrity.
- **No-False-Evidence Rule:** If a section is missing or falls below the quality threshold (`extraction_quality < 0.45`), the engine records an explicit `extraction_incomplete` diagnostic and suppresses severity escalation rather than treating missing text as a removed disclosure.
- **Standalone vs. Consolidated Guardrail:** Comparative financial columns within the same statement (Current Year vs. Previous Year column) and entity scope (Standalone vs. Consolidated) are tagged before ratio computation so cross-year comparisons never mix scopes.

---

## 3. Six-Module Forensic Comparison Architecture

1. **Auditor Remark Detection (`auditor_analyzer`):** Monitors Independent Auditor's Report & Key Audit Matters (CARO / SA 700 / SA 705 / SA 706 / SA 570) for qualified/adverse/disclaimer opinions, Emphasis of Matter, Going Concern material uncertainty, Internal Financial Control (IFC) qualifications, and newly introduced KAMs.
2. **Related-Party Transaction Analysis (`related_party_analyzer`):** Evaluates Ind AS 24 / AS 18 disclosures for surges in loans/advances to subsidiaries/associates/promoters, corporate guarantees, KMP remuneration, and uncollected year-end balances, while surfacing benign explanations (e.g., working-capital centralization or subsidiary capex).
3. **Accounting Policy Changes (`accounting_policy_analyzer`):** Compares Significant Accounting Policies across revenue recognition, depreciation, inventory, leases, impairment, provisioning, and financial instruments. Explicitly cross-references statutory effective dates (Ind AS 115, Ind AS 116) to separate mandatory adoption from discretionary shifts.
4. **Contingent Liability Analysis (`contingent_liability_analyzer`):** Tracks Ind AS 37 / AS 29 disclosures (tax disputes, legal claims, guarantees, commitments), growth relative to net worth, and qualitative shifts in probability language ("remote" to "possible" / "disputed").
5. **Financial Language & Semantic NLP (`nlp_analyzer`):** Combines an ex-ante domain distress lexicon (liquidity stress, default/delay, debt restructuring, regulatory inquiry, internal control weakness, material uncertainty) with sentence-level cosine similarity (`SentenceTransformer` embeddings with TF-IDF fallback) to identify newly added risk statements and softened/removed risk disclosures.
6. **Financial Ratio & Anomaly Analysis (`financial_analyzer`):** Computes and diffs Current Ratio, Quick Ratio, Debt-to-Equity, Interest Coverage, Operating Cash Flow, Net Profit Margin, ROE, Receivables Turnover, Inventory Turnover, and Cash Flow-to-Net-Profit (accrual quality), complemented by an out-of-sample `IsolationForest` anomaly score.

---

## 4. Transparent Scoring Framework (0–100)

| Category | Weight | Rationale |
|---|---:|---|
| Auditor Concerns | 25% | Highest statutory credibility; independent external gatekeeper |
| Related-Party Transactions | 15% | Key tunnelling/diversion channel in Indian promoter-led groups |
| Accounting Policy Changes | 15% | Earnings management and timing-shift risk |
| Contingent Liabilities | 15% | Off-balance-sheet tail risk and litigation/tax build-up |
| Financial Language Changes | 15% | Forward-looking tone shifts and hedged risk disclosures |
| Financial Ratio Deterioration | 15% | Quantitative liquidity, solvency, and cash-conversion stress |

**Provisional Score Interpretation (Never Reported as Fraud Probability):**
- **0–19:** Low number of detected warning signals
- **20–39:** Limited warning signals
- **40–59:** Moderate warning signals
- **60–79:** Elevated warning signals
- **80–100:** High concentration of warning signals

Every individual flag must preserve: category, prior-year observation, current-year observation, verbatim evidence snippet, exact page reference(s), change explanation, scoring rationale, confidence level, and plausible non-fraud/benign alternative explanations.

---

## 5. Look-Ahead Bias & Data Leakage Prevention

1. **Publication-Date Anchoring:** Lead times are measured from the actual AGM/exchange filing date ($t_{\text{pub}}$), not March 31 fiscal year-end, ensuring the information was genuinely public before the distress event.
2. **Exclusion of Recast Statements:** Post-crisis NCLT-ordered recast financial statements (e.g., IL&FS / ITNL FY 2015–18 recasts) are strictly excluded from predictive backtest inputs.
3. **Ex-Ante Lexicon & Rules:** Keyword lists and accounting rules are derived from statutory standards (SA/Ind AS) prior to examining the four target cases.
4. **Leave-One-Company-Out (LOCO) ML Validation:** Any fitted scaler or `IsolationForest` is trained strictly on peer/non-target firm-years prior to evaluating a held-out company.
5. **Ablation Benchmarking:** Backtesting evaluates four configurations—Rule-Based, NLP-Based, ML Anomaly (`IsolationForest`), and Combined—reporting Precision, Recall, F1, FPR, FNR, ROC-AUC (with explicit small-sample caveats), and lead time.

---

## 6. Healthy-Peer Selection Protocol

Peers are selected **ex-ante** at the start of the comparison period using four criteria:
1. **Same Sub-Sector & Regulator:** Identical RBI/SEBI/DGCA reporting framework (HFC vs. HFC, airline vs. airline, diversified NBFC vs. diversified NBFC).
2. **Comparable Business Model & Scale Tier:** Matching revenue/asset structure where feasible in the Indian listed universe.
3. **Contemporaneous Financial Health:** Stable investment-grade ratings, positive interest coverage, and absence of CIRP/default during the comparison window.
4. **Public Archive Completeness:** Complete BSE/NSE annual reports for the exact fiscal years tested.
