# Universal Adaptive Forensic Document Intelligence Architecture (v5)

**Architecture Version:** v5.0 (Configuration-Driven Multi-Engine Document Intelligence)  
**Target Stack:** Python 3.14 + FastAPI + SQLAlchemy / SQLite + React 19 + TypeScript + Tailwind CSS + Recharts

---

## 1. Architectural Shift Overview

Prior to the v5 refactor (`research/ARCHITECTURAL_AUDIT.md`), adding support for unfamiliar Indian corporate annual reports (e.g., Schedule III Division III NBFC/CIC statements or date-only table headers omitting `"Particulars"`) required editing Python `if/elif` chains inside `financial_extractor.py` and hardcoded dictionaries in `sector_profiles.py`.

The v5 architecture decouples **document layout variation**, **accounting terminology**, **sector analytical logic**, and **forensic verification** cleanly into external versioned configurations, pluggable extraction providers, a layout-independent canonical data model, deterministic reconciliation gates, and a persistent Knowledge Registry.

```mermaid
flowchart TB
    subgraph Client ["Frontend Research Terminal (React 19 + TypeScript)"]
        UI_UP["Async Upload & Compare UI\n(Progress, Cancel, Retry)"]
        UI_CMP["Forensic Comparison & HITL Panel\n(Unit/Concept/Scope Overrides + Recalculate)"]
        UI_EV["PDF Evidence Viewer\n(Page Highlight, OCR Candidates, Audit Trail)"]
    end

    subgraph Config ["Versioned External Configurations (Zero-Code Updates)"]
        CFG_ONT["backend/app/config/financial_ontology.json\n(v1.0.0 · Canonical Concept Hierarchies)"]
        CFG_SEC["backend/app/config/sector_profiles.json\n(v1.0.0 · 17 Profiles across 16 Sectors + Dates)"]
        KR_DB[("KnowledgeRegistryEntry\n(Human-Verified Mappings + Rollback)")]
    end

    subgraph Engine ["Multi-Engine Extraction, Recovery & Reconciliation Pipeline"]
        DOC_ID["Company & Document Classifier\n(Legal Entity, CIN/BSE/NSE, Sector, Annual Report Gate)"]
        ROUTER["ExtractionRouter + PageExtractionCache\n(Native -> Layout/pymupdf4llm -> Tables -> OpenCV+RapidOCR)"]
        RECON["CanonicalFinancialFact & Reconciliation Engine\n(Accounting Identities + Non-Mutating Quarantine)"]
        FORENSIC["6 Forensic Analyzers & Scoped NLP\n(Auditor, RPT, Policy, Contingent, Language, Ratios)"]
        ML_GUARD["Audited Isolation Forest\n(StandardScaler + Min 5 Valid Ratios Gate)"]
    end

    DB[("SQLite + SQLAlchemy ORM\n(Reports, Analyses, LineItems, ComparisonJobs)")]

    UI_UP <-->|REST / Async Jobs| DOC_ID
    DOC_ID --> ROUTER
    CFG_ONT --> ROUTER
    KR_DB --> ROUTER
    ROUTER --> RECON
    RECON --> FORENSIC
    CFG_SEC --> FORENSIC
    FORENSIC --> ML_GUARD
    FORENSIC --> DB
    UI_CMP <-->|HITL Patch + Recalculate| DB
    UI_EV <-->|Page PNG + BBox| DB
```

---

## 2. Core Subsystems

### 2.1 Versioned Financial Ontology (`backend/app/config/financial_ontology.json` + `ontology_loader.py`)
- Externalizes canonical financial concept resolution across Ind AS Schedule III Division II (General Corporate) and Division III (NBFC/HFC/CIC) without Python code edits.
- Encodes `canonical_field`, `statement_types`, `hierarchy_role` (`grand_total`, `total`, `subtotal`, `component`), `valid_contexts` (preventing Non-Current/Current mixing), `include_patterns`, and `exclude_patterns`.
- Precedence order: **Human-Verified Knowledge Registry (`KnowledgeRegistryEntry`)** -> **Versioned Ontology JSON** -> no match (never substitutes unrelated lines).

### 2.2 Configuration-Driven Sector Intelligence (`backend/app/config/sector_profiles.json` + `sector_profiles.py`)
- Defines 17 profiles covering all 16 major Indian corporate classifications (`airline`, `bank`, `nbfc`, `housing_finance`, `core_investment_company`, `insurance`, `manufacturing`, `infrastructure`, `technology`, `pharmaceuticals`, `fmcg`, `energy`, `utilities`, `energy_utilities`, `real_estate`, `conglomerates`, `general`).
- Supports hot-reloading at runtime via `POST /api/v1/sectors/reload` without restarting Uvicorn or modifying source code, and carries `historical_applicability_dates` (e.g., `Ind AS 116: 2019-04-01`).

### 2.3 Modular Multi-Engine Extraction & Bounded Recovery (`backend/app/services/extraction_providers.py`)
- Defines the abstract `ExtractionProvider` interface implemented by:
  - `PyMuPDFNativeProvider` (native text & positional words)
  - `PyMuPDFLayoutProvider` (`pymupdf4llm` layout-aware structural markdown/table text)
  - `PdfPlumberTableProvider` (bordered/coordinate table extraction)
  - `OpenCVRapidOCRProvider` (adaptive resolution rendering, deskewing, CLAHE unsharp sharpening, adaptive binarization, PP-OCRv6 ONNX recognition)
  - `TesseractFallbackProvider` (binary availability gated)
  - `OptionalMultimodalAIProvider` (**strictly disabled by default** unless `user_authorized=True`, `FORENSIC_AI_API_KEY` env var set, and per-document cost budget respected; all extracted document text isolated as untrusted data).
- `ExtractionRouter.recover_page_bounded()` escalates *only failing pages* using bounded retries (`max_recovery_attempts=2`, `recovery_time_budget_sec=20.0`), persists results into SQLite `PageExtractionCache` keyed by `(file_hash, page_number, provider_name)`, and catches third-party provider exceptions cleanly so single-page failures never trigger HTTP 500.

### 2.4 Canonical Fact Model & Reconciliation Engine (`backend/app/services/reconciliation_engine.py`)
- Converts extracted items into layout-independent `CanonicalFinancialFact` objects before ratio calculation.
- Executes Ind AS accounting identity checks (`Assets = Equity + Liabilities`, `Assets = NCA + CA`, `Total CA >= Sum(CA Components)`, `Total Debt = Borrowings + Debt Securities + Subordinated Liabilities + Current Maturities`, `Revenue >= 0`, `PBT vs PAT coherence`, and `3-Activity Cash Flow Sum`).
- **Non-Mutation Principle:** Quarantines discrepant fields (`validation_status = "quarantined"`, capped confidence) cleanly rather than altering extracted figures to force identities to balance.

### 2.5 Audited ML Integrity & Scoring Protection (`backend/app/services/financial_analyzer.py`, `scoring_engine.py`)
- Refuses artificial `IsolationForest` anomaly scoring (`ml_anomaly_available = False`, score `0.0`) whenever fewer than `5` applicable financial ratios are valid instead of feeding zero-imputed sparse vectors into the model.
- Applies `StandardScaler` scaling and `[-5.0, +5.0]` z-score clipping before scoring when `>= 5` valid ratios exist.
- Separates extraction confidence, financial data coverage, and forensic warning severity, marking low-coverage categories in `insufficient_evidence_categories`.

### 2.6 Persistent Adaptive Knowledge Registry & HITL Recalculation
- Stores human-verified terminology/unit mappings (`KnowledgeRegistryEntry`) with strict versioning, `rollback` (`POST /api/v1/knowledge/{id}/rollback`), and explicit rejection of `source="unverified_ai"` (`HTTP 400`).
- Analysts can adjust values, reporting units, canonical concepts, or reporting scopes (`PATCH /api/v1/line-items/{id}/correct`), optionally promote verified mappings into the registry, and run `POST /api/v1/analyses/{id}/recalculate` to update ratios cleanly without re-OCRing PDFs.

### 2.7 Resilient Asynchronous Comparison Jobs (`ComparisonJob`)
- `POST /api/v1/analyses/compare-async`, `GET /api/v1/compare-jobs/{id}`, `POST /api/v1/compare-jobs/{id}/cancel`, and `POST /api/v1/compare-jobs/{id}/retry` execute heavy multi-hundred-page report comparisons asynchronously with stage progress, memory cleanup (`gc.collect()`), failure capture, and zero orphaned/partial database runs on failure.
