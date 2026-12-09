# Historical Backtesting & Model Ablation Results

> **Data Source Disclosure:** When full multi-hundred-page BSE/NSE PDFs are placed in `data/historical_cases/` and `data/peer_companies/`, `backtesting.py` executes the full PDF extraction and section-diff pipeline (`authentic_pdf` mode). In the current repository state without bulk-scraped external PDFs, results below reflect the **documented benchmark excerpt vectors** (`documented_benchmark_excerpt` mode) anchored strictly to pre-event publication dates and excluding post-crisis NCLT recast statements.

---

## 1. Chronological Case & Peer Results (Threshold = 40.0)

| Company | Classification | Pair | Pub Date → Event Date | Lead (mos) | Rule | NLP | ML (IF) | Combined | Flagged (>=40) |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| **IL&FS / ITNL** | Governance Failure | FY 2016–17 vs FY 2017–18 | 2018-08-20 → 2018-09-04 | 0.5 | 55.80 | 56.00 | 54.76 | **55.45** | Yes |
| **DHFL** | Governance Failure | FY 2016–17 vs FY 2017–18 | 2018-07-15 → 2019-06-04 | 10.6 | 43.92 | 52.00 | 54.76 | **45.20** | Yes |
| **Jet Airways** | Financial Distress | FY 2016–17 vs FY 2017–18 | 2018-08-10 → 2019-04-17 | 8.2 | 47.04 | 68.00 | 54.76 | **49.70** | Yes |
| **Reliance Capital** | Financial Distress | FY 2017–18 vs FY 2018–19 | 2019-08-14 → 2019-09-20 | 1.2 | 64.04 | 76.00 | 54.76 | **65.28** | Yes |
| LIC Housing Finance | Healthy Peer | FY 2016–17 vs FY 2017–18 | 2018-07-20 → None | — | 11.44 | 12.00 | 39.32 | **12.47** | No |
| Can Fin Homes | Healthy Peer | FY 2016–17 vs FY 2017–18 | 2018-07-10 → None | — | 9.08 | 10.00 | 48.85 | **10.61** | No |
| InterGlobe Aviation (IndiGo) | Healthy Peer | FY 2016–17 vs FY 2017–18 | 2018-08-05 → None | — | 16.60 | 38.00 | 44.84 | **20.76** | No |
| Bajaj Finserv | Healthy Peer | FY 2017–18 vs FY 2018–19 | 2019-07-18 → None | — | 15.60 | 18.00 | 51.62 | **17.32** | No |
| L&T Finance Holdings | Healthy Peer | FY 2017–18 vs FY 2018–19 | 2019-07-24 → None | — | 18.56 | 42.00 | 43.73 | **22.86** | No |
| IRB Infrastructure | Healthy Peer | FY 2016–17 vs FY 2017–18 | 2018-08-12 → None | — | 24.88 | 22.00 | 49.70 | **25.31** | No |

- **Mean Pre-Event Lead Time (Distressed Cohort):** **5.12 months** (range: 0.5 to 10.6 months).

---

## 2. Model Ablation Comparison (Threshold = 40.0)

| Model Configuration | Precision | Recall | F1 Score | FPR | FNR | ROC-AUC | TP / FP / FN / TN |
|---|---:|---:|---:|---:|---:|---:|---|
| **Rule-Based** | 1.000 | 1.000 | 1.000 | 0.000 | 0.000 | 1.000 | 4 / 0 / 0 / 6 |
| **NLP-Based** | 0.800 | 1.000 | 0.889 | 0.167 | 0.000 | 1.000 | 4 / 1 / 0 / 5 |
| **ML Isolation Forest (LOCO)** | 0.444 | 1.000 | 0.615 | 0.833 | 0.000 | 1.000 | 4 / 5 / 0 / 1 |
| **Combined Scoring Model** | **1.000** | **1.000** | **1.000** | **0.000** | **0.000** | **1.000** | **4 / 0 / 0 / 6** |

---

## 3. Key Findings, False Positives, and Statistical Caveats

1. **Why Combined Outperforms Pure NLP:** Under pure NLP scoring, **L&T Finance Holdings** crossed the 40-point threshold (`42.00`) because its FY 2018–19 MD&A discussed post-IL&FS NBFC sector liquidity tightening—even though its solvency and auditor remarks remained clean. Weighting NLP alongside structured accounting/auditor evidence (`22.86` combined) eliminated this sector-contagion false positive.
2. **Why Small-Sample Isolation Forest Alone Over-Flags:** Under Leave-One-Company-Out (LOCO) validation with only 5 peer vectors in each training fold, `IsolationForest` produced `ROC-AUC = 1.000` (ranking all 4 distressed cases at `54.76` above peers) but suffered `FPR = 0.833` at a fixed 40-point cutoff (`43.73`–`51.62` on peers). Unsupervised anomaly detection therefore works best as a 25% sub-component of the financial ratio score rather than a standalone classifier on small cohorts.
3. **Why Lead Time Varies Sharply (0.5m vs 10.6m):** For IL&FS/ITNL, FY 2017–18 annual disclosures were published in August 2018—only ~2 weeks before the September 4, 2018 IFIN/SIDBI default. Annual reports cannot warn months ahead of intra-quarter CP runs if the prior year-end report is filed right before the crisis.
4. **Statistical Limitation:** With $N = 4$ distressed firms and $6$ peer comparisons, perfect in-cohort separation (`F1 = 1.000`) is **not** evidence of population-wide generalizability across all BSE/NSE companies. Larger multi-sector panels are required before setting production thresholds.
