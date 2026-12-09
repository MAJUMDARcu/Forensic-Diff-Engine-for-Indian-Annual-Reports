# Research Limitations, Data Constraints, and Scope Boundaries

## 1. Statistical Sample Size Limitations
- The historical distress evaluation covers **4 primary corporate groups** (IL&FS/ITNL, DHFL, Jet Airways, Reliance Capital) paired with sector peers (~8–12 comparison pairs).
- With $N = 4$ distressed cases, metrics such as Precision, Recall, F1, and ROC-AUC are **exploratory case-study indicators** with wide statistical uncertainty. They cannot establish generalizable population-wide predictive power across all NSE/BSE-listed equities.

## 2. Lagging Disclosure Cadence
- Indian annual reports for a fiscal year ending March 31 are typically finalized and filed 2–6 months later (May–September).
- Rapid liquidity shocks (e.g., commercial paper freezes between June and September 2018 in IL&FS) can unfold faster than the annual reporting cycle. The engine detects structural, accounting, and language precursors present at the prior balance sheet / AGM sign-off date—not intra-quarter cash runs.

## 3. Mandatory Accounting Standard Transitions vs. Discretionary Changes
- Indian listed companies adopted **Ind AS** in phased waves (FY 2016–17 / FY 2017–18; NBFCs in FY 2018–19), followed by **Ind AS 115** (Revenue, FY 2018–19) and **Ind AS 116** (Leases, FY 2019–20).
- Statutory adoptions cause large, legitimate shifts in balance sheet lease liabilities, depreciation, and policy wording. Although the policy analyzer classifies known statutory transitions separately, unusual formatting can still generate residual false positives.

## 4. PDF & OCR Acquisition Constraints
- Stock exchange archives (BSE/NSE) and third-party aggregators use anti-bot gates, and several legacy investor-relations portals for resolved/liquidated entities are offline or fragmented. Automated bulk scraping is intentionally avoided; authentic PDFs must be supplied locally by the researcher.
- In environments lacking system `tesseract` or `poppler`, scanned PDFs rely on optional pure-Python/ONNX OCR (`rapidocr-onnxruntime`) or are flagged with `extraction_incomplete` rather than fabricated or silently diffed.

## 5. No Fraud Determination Claim
- A high forensic warning score reflects a **concentration of textual, auditor, governance, and financial ratio anomalies** relative to the prior year.
- Corporate distress (e.g., Jet Airways' operational and cost-structure collapse) frequently occurs without proven accounting fraud, and benign corporate events (mergers, capex expansions, statutory Ind AS shifts) can trigger legitimate changes in related-party flows or accounting policies.
