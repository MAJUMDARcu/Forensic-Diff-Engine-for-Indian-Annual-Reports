# Forensic Diff Engine: Universal Adaptive Financial Intelligence for Indian Annual Reports

A reproducible, evidence-backed financial forensic research terminal that compares consecutive annual reports of Indian publicly listed companies (e.g., `FY 2017–18` vs. `FY 2018–19`) to detect early warning signals across statutory audit disclosures, related-party transactions, accounting policy shifts, contingent liabilities, management narrative language, and sector-adaptive financial ratios.

> **Research Disclaimer:** Composite scores (`0–100`) measure the concentration and severity of disclosed warning signals supported by page-level evidence. Scores are **not** calibrated probabilities of fraud, missing/unreadable data never maps to zero risk, and corporate financial distress is explicitly distinguished from governance failure or adjudicated fraud.

---

## System Architecture (v5 Universal Adaptive Engine)

```mermaid
flowchart TB
    UI["React 19 + TypeScript + Tailwind + Recharts\n(Dark Research Terminal + HITL Correction + Async Jobs)"]
    API["FastAPI REST API\n(Sync & Async Upload/Compare, Cancel/Retry, Knowledge Registry, Hot-Reload)"]
    CFG["Versioned Configs\n(financial_ontology.json v1.0.0 + sector_profiles.json v1.0.0 across 16 Sectors)"]
    ROUTER["Multi-Engine ExtractionRouter + PageExtractionCache\n(PyMuPDF Native -> pymupdf4llm Layout -> pdfplumber Tables -> OpenCV + RapidOCR)"]
    RECON["CanonicalFinancialFact & Reconciliation Engine\n(Ind AS Accounting Identities + Non-Mutating Quarantine)"]
    MOD["6 Forensic Diff Modules + Audited IsolationForest\n(Auditor, RPT, Policy, Contingent, NLP, Ratios w/ StandardScaler >= 5 Features Guard)"]
    DB[("SQLite + SQLAlchemy ORM\n(Reports, Analyses, LineItems, KnowledgeRegistry, PageCache, ComparisonJobs)")]

    UI <-->|JSON / Multipart PDF| API
    CFG --> ROUTER
    CFG --> MOD
    API --> ROUTER
    ROUTER --> RECON
    RECON --> MOD
    MOD --> DB
    API <--> DB
```

---

## Key Capabilities & External Configuration

1. **Configuration-Driven Financial Ontology (`backend/app/config/financial_ontology.json`)**
   - Externalizes Ind AS Schedule III Division II (General Corporate) and Division III (NBFC/HFC/CIC) canonical concepts (`Debt securities`, `Borrowings (other than debt securities)`, `Subordinated liabilities`, `Operating Cash Flow`, etc.) without hardcoded Python label rules.
2. **16-Sector Runtime Configuration (`backend/app/config/sector_profiles.json`)**
   - Covers `airline`, `bank`, `nbfc`, `housing_finance`, `core_investment_company`, `insurance`, `manufacturing`, `infrastructure`, `technology`, `pharmaceuticals`, `fmcg`, `energy`, `utilities`, `energy_utilities`, `real_estate`, `conglomerates`, and `general`.
   - Reloadable without server restarts via `POST /api/v1/sectors/reload`.
3. **Multi-Engine Extraction & Bounded Recovery (`extraction_providers.py`, `document_intelligence.py`, `financial_extractor.py`)**
   - Combines PyMuPDF native positional text, `pymupdf4llm` layout extraction, `pdfplumber` tables, OpenCV preprocessing (300–380 DPI rendering, affine deskewing, CLAHE sharpening, adaptive thresholding), and offline `RapidOCR` (`PP-OCRv6`).
   - Caches expensive recovery results per `(file_hash, page_number, provider_name)` in SQLite `page_extraction_cache`, bounded by max recovery attempts (`2`) and time budget (`20s`).
   - External cloud AI (`OptionalMultimodalAIProvider`) is **disabled by default** (`100%` offline baseline); requires explicit user consent (`user_authorized=True`), `FORENSIC_AI_API_KEY`, and strict call budgets.
4. **Canonical Reconciliation & Honest ML Integrity (`reconciliation_engine.py`, `financial_analyzer.py`)**
   - Converts extracted items into layout-independent `CanonicalFinancialFact` records and validates Ind AS accounting equations, quarantining failures without fabricating or altering digits.
   - `IsolationForest` anomaly detection applies `StandardScaler` and **refuses scoring when `< 5` applicable ratios are valid** (`ml_anomaly_available = false`), preventing zero-imputed sparse distortion.
5. **Persistent Knowledge Registry & HITL Correction Workflow**
   - Analysts can adjust line-item amounts, units, canonical concepts, or reporting scopes (`PATCH /api/v1/line-items/{id}/correct`), promote verified mappings to `KnowledgeRegistryEntry` (`POST /api/v1/knowledge`, blocking `unverified_ai`), roll back versions (`POST /api/v1/knowledge/{id}/rollback`), and recompute ratios immediately (`POST /api/v1/analyses/{id}/recalculate`).
6. **Asynchronous Resilient Comparison Jobs**
   - `POST /api/v1/analyses/compare-async`, `GET /api/v1/compare-jobs/{id}`, `POST /api/v1/compare-jobs/{id}/cancel`, and `POST /api/v1/compare-jobs/{id}/retry` execute multi-hundred-page report diffs asynchronously with progress updates and atomic database persistence.

---

## Project Structure

```text
backend/
  app/
    main.py                               # FastAPI entrypoint + DB init
    api/routes.py                         # REST API (uploads, async jobs, knowledge, recalculate, sectors)
    config/
      financial_ontology.json             # Versioned canonical Ind AS / Division III concepts
      sector_profiles.json                # Versioned 16-sector financial & regulatory profiles
    core/                                 # Config, logging, PDF upload security validation
    database/session.py                   # SQLAlchemy SQLite session & schema migrations
    models/                               # ORM models & Pydantic schemas
    services/
      company_identifier.py               # Legal entity, CIN/BSE/NSE, sector & annual report detector
      extraction_providers.py             # ExtractionRouter, provider adapters, PageExtractionCache
      document_intelligence.py            # OpenCV deskew/CLAHE/binarization & RapidOCR table recovery
      ontology_loader.py                  # Ontology + Knowledge Registry concept matcher
      reconciliation_engine.py            # CanonicalFinancialFact & non-mutating accounting checks
      financial_extractor.py              # Column header mapping, unit normalization, Debt derivation
      financial_analyzer.py               # 10 ratio formulas + guarded StandardScaler IsolationForest
      auditor_analyzer.py                 # SA 700/701/570, ADT-3 resignation, KAM & IFC analysis
      related_party_analyzer.py           # Ind AS 24 RPT extraction & anomaly flags
      accounting_policy_analyzer.py       # Policy & statutory Ind AS transition classifier
      contingent_liability_analyzer.py    # Ind AS 37 disputes, guarantees & risk language shifts
      nlp_analyzer.py                     # Sentence-BERT / TF-IDF semantic shift & distress lexicons
      scoring_engine.py                   # 0-100 risk aggregator + confidence & evidence separation
      backtesting.py                      # Chronological LOCO backtesting & model ablation
  tests/                                  # 44 automated pytest tests across v1-v5 suites
frontend/
  src/
    components/                           # Score badges & Recharts financial/backtesting charts
    pages/                                # Dashboard, Company Analysis, Forensic Comparison + HITL, Evidence Viewer, Backtesting Lab
    services/api.ts                       # Typed REST & async job polling client
    types/api.ts                          # TypeScript interfaces
data/
  backups/                                # Pre-migration SQLite backups
  sample_demo/                            # Synthetic DEMO SAMPLE PDFs for reproducible testing
  annual_reports/                         # User/authentic uploaded PDFs (e.g., Jet Airways & IL&FS)
research/                                 # Audit, Architecture, Ground-Truth, Benchmark & Scorecard reports
```

---

## Local Setup, Offline Models & Verification

### 1. Backend & Offline Model Setup
```powershell
python -m venv .venv
.\.venv\Scripts\activate
pip install -r backend/requirements.txt
```
- **Offline OCR Models (`RapidOCR`):** `PP-OCRv6_det_small.onnx` and `PP-OCRv6_rec_small.onnx` are bundled/downloaded automatically inside `.venv/Lib/site-packages/rapidocr/models/` on first OCR invocation. No cloud API key is required.
- **Database Backups:** SQLite defaults to `data/forensic_diff.sqlite`. Tables (`page_extraction_cache`, `knowledge_registry_entries`, `comparison_jobs`, etc.) initialize automatically on startup. Create a file backup in `data/backups/` before schema upgrades.
- **Start FastAPI Server:**
```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

### 2. Frontend Setup & Production Build
```powershell
cd frontend
npm install
npm run dev -- --host 127.0.0.1 --port 5173
# Production build:
npm run build
```
Open `http://127.0.0.1:5173` in your browser.

### 3. Automated Testing
Run the complete backend verification suite (currently **44 passed, 0 failed, 0 skipped**):
```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -v
```
Run TypeScript type-checking and Vite bundling:
```powershell
cd frontend
npm run build
```

### 4. Container Deployment (Optional)
```powershell
docker compose up --build
```
*(Mounts persistent storage for `data/` and packages backend/frontend services together.)*

---

## Research & Validation Reports

- Architectural Audit & Pre-Refactor Baseline: [ARCHITECTURAL_AUDIT.md](research/ARCHITECTURAL_AUDIT.md)
- Universal v5 System Architecture: [UNIVERSAL_ENGINE_ARCHITECTURE.md](research/UNIVERSAL_ENGINE_ARCHITECTURE.md)
- Extraction & Bounded Recovery Benchmarks: [EXTRACTION_RECOVERY_BENCHMARK.md](research/EXTRACTION_RECOVERY_BENCHMARK.md)
- Unseen Company & 16-Sector Generalization: [UNSEEN_COMPANY_VALIDATION.md](research/UNSEEN_COMPANY_VALIDATION.md)
- Ground-Truth Financial Verification: [FINANCIAL_GROUND_TRUTH.md](research/FINANCIAL_GROUND_TRUTH.md)
- Final Quality Scorecard: [FINAL_QUALITY_SCORECARD.md](research/FINAL_QUALITY_SCORECARD.md)
- Remaining Limitations & Scope Boundaries: [REMAINING_LIMITATIONS.md](research/REMAINING_LIMITATIONS.md)
