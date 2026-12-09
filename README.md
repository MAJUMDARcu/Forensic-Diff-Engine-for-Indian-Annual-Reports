# Forensic Diff Engine: Detecting Early Warning Signals in Indian Corporate Annual Reports

A reproducible, evidence-backed financial forensic research tool that compares two consecutive annual reports of an Indian publicly listed company (e.g., `FY 2017–18` vs. `FY 2018–19`) to surface early warning signals across statutory audit disclosures, related-party transactions, accounting policy shifts, contingent liabilities, management narrative tone, and financial ratios.

> **Research Disclaimer:** This system measures the concentration of disclosed risk, governance, accounting, and ratio anomalies between consecutive annual reports. Scores (`0–100`) are **not** probabilities of fraud, and corporate financial distress is explicitly distinguished from governance failure or adjudicated fraud.

---

## System Architecture

```mermaid
flowchart LR
    UI["React 19 + TypeScript + Tailwind + Recharts\n(Financial Research Terminal)"]
    API["FastAPI REST API\n(PDF Magic-Byte & Size Validation, SHA-256 Dedup)"]
    EXT["PDF Extractor & Quality Gate\n(PyMuPDF + pdfplumber + OCR Hook)"]
    SEC["Indian Annual Report Section Classifier\n(SA 700/701, Ind AS 24/37, Schedule III)"]
    MOD["6 Forensic Diff Modules\n(Auditor, RPT, Policy, Contingent, NLP, Ratios)"]
    ML["NLP & ML Layer\n(Sentence-BERT / TF-IDF + Isolation Forest)"]
    SCORE["Transparent Scoring Engine\n(0-100 Weighted + Evidence + Benign Alternatives)"]
    DB[("SQLite + SQLAlchemy ORM")]

    UI <-->|JSON / Multipart PDF| API
    API --> EXT
    EXT -->|Quality Score >= 0.45| SEC
    SEC --> MOD
    SEC --> ML
    MOD --> SCORE
    ML --> SCORE
    SCORE --> DB
    API <--> DB
```

---

## Key Capabilities

1. **Reliable PDF Ingestion (`backend/app/services/pdf_extractor.py`)**
   - Validates `%PDF-` magic header, file size limits (100 MB), sanitized filenames, and SHA-256 duplicates.
   - Extracts text via PyMuPDF (`pymupdf`) and tables via `pdfplumber`.
   - Detects scanned/image-only pages, invokes Tesseract OCR when available (`pytesseract`), and enforces an **Extraction Quality Gate**: missing or unreadable pages are flagged (`extraction_incomplete`) and never treated as suspicious removals.
2. **Indian Statutory Section Alignment (`section_classifier.py`, `text_comparator.py`)**
   - Filters Table of Contents false headings and aligns Independent Auditor's Report, Key Audit Matters, MD&A, Corporate Governance, Balance Sheet, P&L, Cash Flow, Significant Accounting Policies, Related Party Transactions, Contingent Liabilities, and Notes.
3. **Six Forensic Modules**
   - **Auditor Concerns (25%):** Qualified/Adverse/Disclaimer opinions, Going Concern (SA 570), Emphasis of Matter, IFC/CARO observations, and KAM escalations with negation filtering.
   - **Related-Party Transactions (15%):** Ind AS 24 loans/advances, guarantees, promoter/director exposures, and unsecured/interest-free/overdue modifiers.
   - **Accounting Policies (15%):** Distinguishes mandatory statutory transitions (e.g., **Ind AS 115** / **Ind AS 116**) from discretionary estimate shifts (e.g., extending useful asset lives).
   - **Contingent Liabilities (15%):** Tracks Ind AS 37 tax disputes, legal claims, guarantees, and risk-language escalation.
   - **Financial Language NLP (15%):** Ex-ante distress lexicons paired with sentence-level cosine similarity (`SentenceTransformer` with deterministic `TF-IDF` offline fallback).
   - **Financial Ratios + ML Anomaly (15%):** Computes 10 ratios (including double-negative protection on Cash Flow to Net Profit) + Leave-One-Company-Out `IsolationForest` anomaly scoring.
4. **Evidence-Backed Reporting & Historical Backtesting**
   - Every flag includes category, prior/current observations, verbatim snippet, page numbers, score rationale, confidence level, and plausible non-fraud alternative explanations.
   - Chronological backtesting evaluates **IL&FS/ITNL**, **DHFL**, **Jet Airways**, and **Reliance Capital** against matched healthy sector peers (`LIC Housing Finance`, `Can Fin Homes`, `InterGlobe Aviation / IndiGo`, `Bajaj Finserv`, `L&T Finance Holdings`, `IRB Infrastructure`).

---

## Project Structure

```text
backend/
  app/
    main.py                     # FastAPI entry point + SQLite init
    api/routes.py               # REST endpoints (/companies, /reports/upload, /analyses, /backtesting, /demo/seed)
    core/                       # Settings, logging, PDF security validation
    database/session.py         # SQLAlchemy engine & session management
    models/                     # ORM models & Pydantic schemas
    services/                   # Extraction, sectioning, 6 analyzers, scoring, sample generator, backtesting
  tests/                        # Pytest unit & integration suite (10 tests)
frontend/
  src/
    components/                 # Score badges, category & ratio Recharts visualizations
    pages/                      # Dashboard, Company Analysis, Forensic Comparison, Evidence Viewer, Backtesting Lab
    services/api.ts             # Typed REST client
    types/api.ts                # TypeScript interfaces
data/
  sample_demo/                  # Clearly labeled generated sample annual report PDFs
  historical_cases/             # Place authentic BSE/NSE historical PDFs here
  peer_companies/               # Place authentic healthy peer PDFs here
research/
  methodology.md                # Forensic & anti-leakage research design
  historical_timelines.md       # Verified timelines, BSE/NSE codes, and peer cohort
  backtesting_results.md        # Chronological LOCO & model ablation results
  limitations.md                # Sample size, lagging disclosure, and Ind AS caveats
```

---

## Local Setup & Execution

### 1. Backend (FastAPI + SQLite)
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r backend/requirements.txt

# Run backend API server
uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

### 2. Frontend (React + TypeScript + Vite)
```powershell
cd frontend
npm install
npm run dev
```
Open `http://localhost:5173` in your browser, click **Load Sample Demo PDFs** (to inspect the clearly labeled synthetic stressed vs. healthy demonstration reports immediately), or register a company and upload two consecutive annual report PDFs.

### 3. Automated Tests & Production Build
```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -v
cd frontend; npm run build
```

### 4. Docker (Optional)
```powershell
docker compose up --build
```
*(Includes `tesseract-ocr` inside the backend container for scanned-PDF OCR support.)*

---

## Sample & Historical Data Disclosure
- `data/sample_demo/` contains **synthetic demonstration PDFs** (`Sample_Stressed_HousingFin_FY2017_18.pdf`, `Sample_Stressed_HousingFin_FY2018_19.pdf`, `Sample_Healthy_PeerHFC_FY2017_18.pdf`, `Sample_Healthy_PeerHFC_FY2018_19.pdf`) clearly marked `DEMO SAMPLE` for reproducible UI and pipeline testing.
- Authentic full historical PDFs from BSE/NSE can be placed into `data/historical_cases/` and `data/peer_companies/`; `backtesting.py` automatically detects and parses full PDFs when present.
