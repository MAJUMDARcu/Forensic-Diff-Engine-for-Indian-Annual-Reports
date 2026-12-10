"""FastAPI route handlers for Forensic Diff Engine."""

from dataclasses import asdict
from datetime import datetime, timezone
import html
import io
from pathlib import Path
import re
import uuid
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Response, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.core.logging_config import logger
from app.core.security import validate_and_read_pdf
from app.database import session as db_session
from app.database.session import get_db
from app.models.db_models import (
    AnalysisRun,
    AnnualReport,
    Company,
    ComparisonJob,
    DocumentSection,
    FinancialLineItem,
    FinancialMetric,
    ForensicFlag,
    KnowledgeRegistryEntry,
    UploadJob,
)
from app.models.schemas import (
    AnalysisRunDetailOut,
    AnalysisRunSummaryOut,
    AnnualReportDetailOut,
    AnnualReportOut,
    CompanyCreate,
    CompanyOut,
    CompanySectorUpdate,
    CompareRequest,
    ComparisonJobOut,
    DashboardStatsOut,
    FinancialLineItemOut,
    KnowledgeRegistryEntryCreate,
    KnowledgeRegistryEntryOut,
    LineItemCorrectionRequest,
    ReportCompanyReassign,
    UploadJobOut,
)
from app.services.backtesting import run_historical_backtest
from app.services.company_identifier import (
    identify_company_metadata,
    normalize_fiscal_year_label,
    validate_comparison_compatibility,
)
from app.services.pdf_extractor import extract_pdf_document
from app.services.sample_generator import generate_demo_report_pair
from app.services.scoring_engine import run_forensic_comparison
from app.services.section_classifier import IdentifiedSection, classify_sections
from app.services.sector_profiles import SECTOR_PROFILES, reload_sector_profiles, resolve_sector_profile

router = APIRouter()


def _company_core_phrase(name: str) -> str:
    """Extract distinctive core name tokens (ignoring corporate suffixes and parenthetical notes)."""
    cleaned = re.sub(r"\([^)]*\)", " ", name)
    cleaned = re.sub(r"\b(?:limited|ltd|private|pvt|corp|corporation|inc|india)\b\.?", " ", cleaned, flags=re.I)
    return re.sub(r"\s+", " ", cleaned).strip().lower()


def _check_entity_text_mismatch(db: Session, company: Company, opening_text: str) -> str | None:
    """Warn if opening pages appear to belong to another entity rather than the selected company."""
    text_lower = opening_text.lower()
    target_core = _company_core_phrase(company.name)
    if target_core and len(target_core) >= 4 and target_core in text_lower:
        return None
    for other in db.scalars(select(Company)).all():
        if other.id == company.id:
            continue
        other_core = _company_core_phrase(other.name)
        if other_core and len(other_core) >= 4 and other_core in text_lower:
            return (
                f"Entity identity notice: Selected company '{company.name}' was not matched in opening pages, "
                f"whereas '{other.name}' appeared in the extracted text."
            )
    return None


def _persist_extracted_report(
    db: Session,
    company: Company,
    fiscal_year: str,
    filing_date: str | None,
    file_name: str,
    file_path: Path,
    file_hash: str,
    file_size_bytes: int,
    is_demo_sample: bool = False,
) -> AnnualReport:
    existing = db.scalar(
        select(AnnualReport).options(joinedload(AnnualReport.company)).where(AnnualReport.file_hash == file_hash)
    )
    if existing:
        owner_name = existing.company.name if existing.company else f"Company #{existing.company_id}"
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "DUPLICATE_PDF",
                "message": (
                    f"Duplicate PDF detected: matches Report #{existing.id} "
                    f"({owner_name}, {existing.fiscal_year}, file '{existing.file_name}')."
                ),
                "existing_report_id": existing.id,
                "existing_company_id": existing.company_id,
                "existing_company_name": owner_name,
                "existing_fiscal_year": existing.fiscal_year,
                "existing_file_name": existing.file_name,
                "existing_file_hash": existing.file_hash,
            },
        )

    extraction = extract_pdf_document(file_path)
    identified = classify_sections(extraction.pages)

    # Automatic Company, CIN, Exchange Code, Standards & Sector Identification
    meta_obj = identify_company_metadata(file_path, [p.text for p in extraction.pages])
    detected_meta = asdict(meta_obj)
    if not is_demo_sample:
        if meta_obj.cin and not company.cin:
            company.cin = meta_obj.cin
        if meta_obj.bse_code and not company.bse_code:
            company.bse_code = meta_obj.bse_code
        if meta_obj.nse_symbol and not company.nse_symbol:
            company.nse_symbol = meta_obj.nse_symbol
        if company.sector.lower() in {"unknown", "", "general"} and meta_obj.detected_sector_key != "general":
            company.sector = meta_obj.detected_sector_display
            company.industry_auto_detected = True
            company.sector_confidence = meta_obj.sector_confidence

    warnings = list(extraction.quality_warnings) + list(meta_obj.notes)
    if not is_demo_sample:
        opening_text = "\n".join(p.text for p in extraction.pages[:10])
        mismatch_warn = _check_entity_text_mismatch(db, company, opening_text)
        if mismatch_warn:
            warnings.append(mismatch_warn)

    norm_fy, _ = normalize_fiscal_year_label(fiscal_year)
    final_fy = norm_fy or fiscal_year

    report = AnnualReport(
        company_id=company.id,
        fiscal_year=final_fy,
        filing_date=filing_date,
        file_name=file_name,
        file_path=str(file_path),
        file_hash=file_hash,
        file_size_bytes=file_size_bytes,
        page_count=extraction.page_count,
        is_scanned=extraction.is_scanned,
        ocr_applied=extraction.ocr_applied,
        ocr_available=extraction.ocr_available,
        extraction_quality_score=extraction.extraction_quality_score,
        quality_warnings=warnings,
        statement_scope=extraction.statement_scope,
        is_demo_sample=is_demo_sample,
        processing_status="ready",
        processing_progress=100,
        processing_stage="completed",
        detected_metadata_json=detected_meta,
    )
    db.add(report)
    db.flush()

    for sec in identified:
        db.add(
            DocumentSection(
                report_id=report.id,
                section_type=sec.section_type,
                title=sec.title,
                start_page=sec.start_page,
                end_page=sec.end_page,
                extraction_quality=sec.extraction_quality,
                word_count=sec.word_count,
                text_content=sec.text_content,
                tables_json=sec.tables_json,
            )
        )
    db.commit()
    db.refresh(report)
    return report


def _execute_and_persist_analysis(
    db: Session,
    company: Company,
    prev_report: AnnualReport,
    curr_report: AnnualReport,
) -> AnalysisRun:
    prev_secs = [
        IdentifiedSection(
            section_type=s.section_type,
            title=s.title,
            start_page=s.start_page,
            end_page=s.end_page,
            extraction_quality=s.extraction_quality,
            word_count=s.word_count,
            text_content=s.text_content,
            tables_json=s.tables_json,
        )
        for s in prev_report.sections
    ]
    curr_secs = [
        IdentifiedSection(
            section_type=s.section_type,
            title=s.title,
            start_page=s.start_page,
            end_page=s.end_page,
            extraction_quality=s.extraction_quality,
            word_count=s.word_count,
            text_content=s.text_content,
            tables_json=s.tables_json,
        )
        for s in curr_report.sections
    ]

    prev_pdf_path = Path(prev_report.file_path) if prev_report.file_path and Path(prev_report.file_path).exists() else None
    curr_pdf_path = Path(curr_report.file_path) if curr_report.file_path and Path(curr_report.file_path).exists() else None

    effective_sector = company.sector
    if (not effective_sector or effective_sector.lower() in {"unknown", "general", ""}) and isinstance(curr_report.detected_metadata_json, dict):
        det_sec = curr_report.detected_metadata_json.get("detected_sector_key")
        if det_sec and det_sec != "general":
            effective_sector = det_sec

    result = run_forensic_comparison(
        prev_sections_list=prev_secs,
        curr_sections_list=curr_secs,
        prev_quality=prev_report.extraction_quality_score,
        curr_quality=curr_report.extraction_quality_score,
        prev_scope=prev_report.statement_scope,
        curr_scope=curr_report.statement_scope,
        prev_pdf_path=prev_pdf_path,
        curr_pdf_path=curr_pdf_path,
        company_name=company.name,
        prev_fiscal_year=prev_report.fiscal_year,
        curr_fiscal_year=curr_report.fiscal_year,
        sector_name=effective_sector,
    )

    run = AnalysisRun(
        company_id=company.id,
        previous_report_id=prev_report.id,
        current_report_id=curr_report.id,
        overall_score=result.overall_score,
        risk_band=result.risk_band,
        extraction_confidence=result.extraction_confidence,
        financial_data_coverage=result.financial_data_coverage,
        financial_extraction_confidence=result.financial_extraction_confidence,
        insufficient_evidence_categories=result.insufficient_evidence_categories,
        sector_profile_used=result.sector_profile_used,
        is_low_quality_warning=result.is_low_quality_warning,
        category_scores_json=result.category_scores,
        section_diffs_json=result.section_diffs,
        model_comparison_json=result.model_comparison,
        summary=result.summary,
    )
    db.add(run)
    db.flush()

    for f in result.flags:
        db.add(
            ForensicFlag(
                analysis_run_id=run.id,
                category=f.category,
                severity=f.severity,
                title=f.title,
                previous_observation=f.previous_observation,
                current_observation=f.current_observation,
                evidence_snippet=f.evidence_snippet,
                page_number=f.page_number,
                previous_page_number=f.previous_page_number,
                section_name=f.section_name,
                change_explanation=f.change_explanation,
                score_contribution=f.score_contribution,
                score_reason=f.score_reason,
                confidence_level=f.confidence_level,
                alternative_explanations_json=f.alternative_explanations,
                financial_relevance=f.financial_relevance,
                recommended_verification=f.recommended_verification,
                is_extraction_warning=f.is_extraction_warning,
            )
        )

    for m in result.metrics:
        db.add(
            FinancialMetric(
                analysis_run_id=run.id,
                metric_name=m.metric_name,
                previous_value=m.previous_value,
                current_value=m.current_value,
                abs_change=m.abs_change,
                pct_change=m.pct_change,
                unit=m.unit,
                status=m.status,
                status_reason=m.status_reason,
                formula_description=m.formula_description,
                previous_confidence=m.previous_confidence,
                current_confidence=m.current_confidence,
                provenance_json=m.provenance_json,
                is_deterioration=m.is_deterioration,
                explanation=m.explanation,
            )
        )

    for li in result.line_items:
        db.add(
            FinancialLineItem(
                analysis_run_id=run.id,
                company_name=li.company_name,
                fiscal_year=li.fiscal_year,
                statement_type=li.statement_type,
                reporting_basis=li.reporting_basis,
                original_label=li.original_label,
                canonical_field=li.canonical_field,
                original_amount=li.original_amount,
                original_unit=li.original_unit,
                normalized_amount_crores=li.normalized_amount_crores,
                pdf_page_number=li.pdf_page_number,
                table_row_index=li.table_row_index,
                table_col_index=li.table_col_index,
                column_header=li.column_header,
                extraction_method=li.extraction_method,
                extraction_confidence=li.extraction_confidence,
                raw_ocr_text=getattr(li, "raw_ocr_text", ""),
                bbox_json=getattr(li, "bbox_json", None),
                alternative_candidates_json=getattr(li, "alternative_candidates_json", []),
                validation_checks_json=getattr(li, "validation_checks_json", []),
            )
        )

    db.commit()
    db.refresh(run)
    return run


def _to_summary(run: AnalysisRun) -> AnalysisRunSummaryOut:
    high_cnt = sum(1 for f in run.flags if f.severity in {"high", "critical"} and not f.is_extraction_warning)
    return AnalysisRunSummaryOut(
        id=run.id,
        company_id=run.company_id,
        company_name=run.company.name,
        previous_report_id=run.previous_report_id,
        current_report_id=run.current_report_id,
        previous_fiscal_year=run.previous_report.fiscal_year,
        current_fiscal_year=run.current_report.fiscal_year,
        overall_score=run.overall_score,
        risk_band=run.risk_band,
        extraction_confidence=run.extraction_confidence,
        financial_data_coverage=run.financial_data_coverage,
        financial_extraction_confidence=run.financial_extraction_confidence,
        insufficient_evidence_categories=run.insufficient_evidence_categories or [],
        sector_profile_used=run.sector_profile_used or "general",
        is_low_quality_warning=run.is_low_quality_warning,
        category_scores_json=run.category_scores_json,
        flag_count=len(run.flags),
        high_risk_flag_count=high_cnt,
        created_at=run.created_at,
    )


@router.get("/health")
def health_check():
    return {"status": "ok", "service": settings.app_name, "version": settings.app_version}


@router.get("/dashboard", response_model=DashboardStatsOut)
def get_dashboard(db: Session = Depends(get_db)):
    companies = db.scalars(select(Company)).all()
    reports = db.scalars(select(AnnualReport)).all()
    runs = db.scalars(
        select(AnalysisRun)
        .options(
            joinedload(AnalysisRun.company),
            joinedload(AnalysisRun.previous_report),
            joinedload(AnalysisRun.current_report),
            joinedload(AnalysisRun.flags),
        )
        .order_by(AnalysisRun.created_at.desc(), AnalysisRun.id.desc())
    ).unique().all()

    # Deduplicate repeated runs for the same (company_id, prev_id, curr_id) so re-runs never inflate KPIs
    latest_by_pair: dict[tuple[int, int, int], AnalysisRun] = {}
    for r in runs:
        key = (r.company_id, r.previous_report_id, r.current_report_id)
        if key not in latest_by_pair:
            latest_by_pair[key] = r
    dedup_runs = list(latest_by_pair.values())

    all_flags = [f for r in dedup_runs for f in r.flags if not f.is_extraction_warning]
    high_flags = sum(1 for f in all_flags if f.severity in {"high", "critical"})
    mod_flags = sum(1 for f in all_flags if f.severity == "moderate")

    return DashboardStatsOut(
        total_companies=len(companies),
        total_reports=len(reports),
        total_analyses=len(dedup_runs),
        high_risk_flags=high_flags,
        moderate_risk_flags=mod_flags,
        recent_analyses=[_to_summary(r) for r in dedup_runs[:10]],
    )


@router.get("/sectors")
def list_sector_profiles():
    """Return all configured Indian corporate industry profiles and sector indicators."""
    return [asdict(prof) for prof in SECTOR_PROFILES.values()]


@router.post("/sectors/reload")
def reload_sectors_config():
    """Hot-reload versioned sector configuration without modifying Python code."""
    profs = reload_sector_profiles()
    return {"status": "reloaded", "count": len(profs), "sector_keys": list(profs.keys())}


@router.get("/knowledge", response_model=list[KnowledgeRegistryEntryOut])
def list_knowledge_entries(active_only: bool = True, db: Session = Depends(get_db)):
    q = select(KnowledgeRegistryEntry).order_by(KnowledgeRegistryEntry.id.desc())
    if active_only:
        q = q.where(KnowledgeRegistryEntry.is_active == True)  # noqa: E712
    return db.scalars(q).all()


@router.post("/knowledge", response_model=KnowledgeRegistryEntryOut, status_code=status.HTTP_201_CREATED)
def add_knowledge_entry(payload: KnowledgeRegistryEntryCreate, db: Session = Depends(get_db)):
    if payload.source == "unverified_ai":
        raise HTTPException(
            status_code=400,
            detail="Unverified AI interpretations cannot be automatically promoted into trusted extraction rules.",
        )
    prev_active = db.scalar(
        select(KnowledgeRegistryEntry)
        .where(
            KnowledgeRegistryEntry.entry_type == payload.entry_type,
            func.lower(KnowledgeRegistryEntry.pattern_key) == payload.pattern_key.strip().lower(),
            KnowledgeRegistryEntry.is_active == True,  # noqa: E712
        )
        .order_by(KnowledgeRegistryEntry.version.desc())
    )
    next_ver = 1
    parent_id = None
    if prev_active:
        prev_active.is_active = False
        next_ver = prev_active.version + 1
        parent_id = prev_active.id

    entry = KnowledgeRegistryEntry(
        entry_type=payload.entry_type.strip(),
        pattern_key=payload.pattern_key.strip().lower(),
        target_value=payload.target_value.strip(),
        statement_type=payload.statement_type.strip(),
        sector_key=payload.sector_key.strip(),
        version=next_ver,
        is_active=True,
        parent_version_id=parent_id,
        source=payload.source.strip(),
        provenance_note=payload.provenance_note.strip(),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.post("/knowledge/{entry_id}/rollback", response_model=KnowledgeRegistryEntryOut)
def rollback_knowledge_entry(entry_id: int, db: Session = Depends(get_db)):
    target = db.get(KnowledgeRegistryEntry, entry_id)
    if not target:
        raise HTTPException(status_code=404, detail="Knowledge registry entry not found.")
    # Deactivate current versions for the same (entry_type, pattern_key) and re-activate parent or target
    restore = db.get(KnowledgeRegistryEntry, target.parent_version_id) if target.parent_version_id else target
    if not restore:
        restore = target
    siblings = db.scalars(
        select(KnowledgeRegistryEntry).where(
            KnowledgeRegistryEntry.entry_type == target.entry_type,
            func.lower(KnowledgeRegistryEntry.pattern_key) == target.pattern_key.lower(),
        )
    ).all()
    for sib in siblings:
        sib.is_active = sib.id == restore.id
    db.commit()
    db.refresh(restore)
    return restore


@router.patch("/companies/{company_id}/sector", response_model=CompanyOut)
def update_company_sector(company_id: int, payload: CompanySectorUpdate, db: Session = Depends(get_db)):
    """Manually confirm or refine a company's sector profile and statutory identifiers."""
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found.")
    prof = resolve_sector_profile(payload.sector)
    company.sector = prof.display_name if payload.sector.lower() in SECTOR_PROFILES else payload.sector.strip()
    company.industry_auto_detected = False
    company.sector_confidence = 1.0
    if payload.cin:
        company.cin = payload.cin.strip().upper()
    if payload.bse_code:
        company.bse_code = payload.bse_code.strip()
    if payload.nse_symbol:
        company.nse_symbol = payload.nse_symbol.strip().upper()
    db.commit()
    db.refresh(company)
    return company


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(db: Session = Depends(get_db)):
    return db.scalars(select(Company).order_by(Company.name)).all()


@router.post("/companies", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
def create_company(payload: CompanyCreate, db: Session = Depends(get_db)):
    clean_name = payload.name.strip()
    existing = db.scalar(select(Company).where(func.lower(Company.name) == clean_name.lower()))
    if existing:
        raise HTTPException(status_code=409, detail=f"Company '{existing.name}' already exists (ID {existing.id}).")
    data = payload.model_dump()
    data["name"] = clean_name
    company = Company(**data)
    db.add(company)
    db.commit()
    db.refresh(company)
    return company


@router.get("/reports", response_model=list[AnnualReportOut])
def list_reports(company_id: int | None = None, db: Session = Depends(get_db)):
    stmt = select(AnnualReport).order_by(AnnualReport.created_at.desc())
    if company_id is not None:
        stmt = stmt.where(AnnualReport.company_id == company_id)
    return db.scalars(stmt).all()


@router.get("/reports/{report_id}", response_model=AnnualReportDetailOut)
def get_report(report_id: int, db: Session = Depends(get_db)):
    report = db.scalar(
        select(AnnualReport).options(joinedload(AnnualReport.sections)).where(AnnualReport.id == report_id)
    )
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    return report


@router.patch("/reports/{report_id}/company", response_model=AnnualReportOut)
def reassign_report_company(report_id: int, payload: ReportCompanyReassign, db: Session = Depends(get_db)):
    """Reassign a misfiled report to its correct legal entity without deleting or re-uploading."""
    report = db.scalar(
        select(AnnualReport).options(joinedload(AnnualReport.sections)).where(AnnualReport.id == report_id)
    )
    if not report:
        raise HTTPException(status_code=404, detail="Report not found.")
    target_company = db.get(Company, payload.company_id)
    if not target_company:
        raise HTTPException(status_code=404, detail="Target company not found.")

    if report.company_id == target_company.id:
        return report

    # Protect relational integrity if an analysis run already references this report
    dependent_run = db.scalar(
        select(AnalysisRun).where(
            (AnalysisRun.previous_report_id == report.id) | (AnalysisRun.current_report_id == report.id)
        )
    )
    if dependent_run:
        raise HTTPException(
            status_code=409,
            detail=f"Cannot reassign Report #{report.id} because Analysis Run #{dependent_run.id} already references it.",
        )

    opening_text = "\n".join(s.text_content[:2500] for s in report.sections[:3])
    mismatch_warn = _check_entity_text_mismatch(db, target_company, opening_text)
    if mismatch_warn:
        raise HTTPException(
            status_code=400,
            detail=f"Entity verification failed: {mismatch_warn}",
        )

    report.company_id = target_company.id
    db.commit()
    db.refresh(report)
    return report


@router.post("/reports/upload", response_model=AnnualReportOut, status_code=status.HTTP_201_CREATED)
async def upload_report(
    company_id: int = Form(...),
    fiscal_year: str = Form(..., min_length=4, max_length=30),
    filing_date: str | None = Form(default=None),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    company = db.get(Company, company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found.")

    raw_bytes, safe_name, file_hash = await validate_and_read_pdf(file)
    stored_name = f"{uuid.uuid4().hex}_{safe_name}"
    dest = settings.upload_dir / stored_name
    dest.write_bytes(raw_bytes)
    logger.info("Stored uploaded PDF '%s' (%d bytes) for company_id=%d", stored_name, len(raw_bytes), company_id)

    try:
        clean_filing_date = filing_date.strip() if filing_date and filing_date.strip() else None
        return _persist_extracted_report(
            db=db,
            company=company,
            fiscal_year=fiscal_year.strip(),
            filing_date=clean_filing_date,
            file_name=safe_name,
            file_path=dest,
            file_hash=file_hash,
            file_size_bytes=len(raw_bytes),
        )
    except HTTPException:
        dest.unlink(missing_ok=True)
        raise


def _process_upload_job_worker(job_id: int) -> None:
    """Background worker processing an uploaded PDF cleanly with transactional progress stages."""
    db = db_session.SessionLocal()
    try:
        job = db.get(UploadJob, job_id)
        if not job:
            return
        job.status = "processing"
        job.progress_pct = 15
        job.stage_message = "Extracting PDF text, layout & hybrid OpenCV OCR..."
        job.updated_at = datetime.now(timezone.utc)
        db.commit()

        pdf_path = Path(job.file_path)
        if not pdf_path.exists():
            raise FileNotFoundError("Stored uploaded PDF file missing on disk.")

        extraction = extract_pdf_document(pdf_path)
        job.progress_pct = 55
        job.stage_message = "Classifying Ind AS sections & identifying corporate entity metadata..."
        job.updated_at = datetime.now(timezone.utc)
        db.commit()

        identified = classify_sections(extraction.pages)
        meta_obj = identify_company_metadata(pdf_path, [p.text for p in extraction.pages])
        detected_meta = asdict(meta_obj)

        company = db.get(Company, job.company_id) if job.company_id else None
        if company is None and job.auto_create_company:
            target_name = meta_obj.legal_name or Path(job.file_name).stem.replace("_", " ").strip()
            existing_co = None
            if meta_obj.cin:
                existing_co = db.scalar(select(Company).where(Company.cin == meta_obj.cin))
            if not existing_co:
                existing_co = db.scalar(select(Company).where(func.lower(Company.name) == target_name.lower()))
            if existing_co:
                company = existing_co
            else:
                company = Company(
                    name=target_name,
                    sector=meta_obj.detected_sector_display,
                    cin=meta_obj.cin,
                    bse_code=meta_obj.bse_code,
                    nse_symbol=meta_obj.nse_symbol,
                    industry_auto_detected=True,
                    sector_confidence=meta_obj.sector_confidence,
                    notes="Automatically registered from uploaded Annual Report PDF.",
                )
                db.add(company)
                db.flush()
            job.company_id = company.id

        if not company:
            raise ValueError("Unable to resolve target company entity for this upload job.")

        if meta_obj.cin and not company.cin:
            company.cin = meta_obj.cin
        if meta_obj.bse_code and not company.bse_code:
            company.bse_code = meta_obj.bse_code
        if meta_obj.nse_symbol and not company.nse_symbol:
            company.nse_symbol = meta_obj.nse_symbol
        if company.sector.lower() in {"unknown", "", "general"} and meta_obj.detected_sector_key != "general":
            company.sector = meta_obj.detected_sector_display
            company.industry_auto_detected = True
            company.sector_confidence = meta_obj.sector_confidence

        job.progress_pct = 85
        job.stage_message = "Persisting extracted sections and quality diagnostics..."
        job.updated_at = datetime.now(timezone.utc)
        db.commit()

        warnings = list(extraction.quality_warnings) + list(meta_obj.notes)
        norm_fy, _ = normalize_fiscal_year_label(job.fiscal_year or meta_obj.detected_fiscal_year)
        final_fy = norm_fy or job.fiscal_year or meta_obj.detected_fiscal_year or "Unknown FY"

        existing_dup = db.scalar(select(AnnualReport).where(AnnualReport.file_hash == job.file_hash))
        if existing_dup:
            job.company_id = existing_dup.company_id
            job.report_id = existing_dup.id
            job.status = "completed"
            job.progress_pct = 100
            job.stage_message = f"Reused existing stored Report #{existing_dup.id} (SHA-256 deduplicated)."
            job.updated_at = datetime.now(timezone.utc)
            db.commit()
            return

        report = AnnualReport(
            company_id=company.id,
            fiscal_year=final_fy,
            filing_date=job.filing_date,
            file_name=job.file_name,
            file_path=job.file_path,
            file_hash=job.file_hash,
            file_size_bytes=job.file_size_bytes,
            page_count=extraction.page_count,
            is_scanned=extraction.is_scanned,
            ocr_applied=extraction.ocr_applied,
            ocr_available=extraction.ocr_available,
            extraction_quality_score=extraction.extraction_quality_score,
            quality_warnings=warnings,
            statement_scope=extraction.statement_scope,
            is_demo_sample=False,
            processing_status="ready",
            processing_progress=100,
            processing_stage="completed",
            detected_metadata_json=detected_meta,
        )
        db.add(report)
        db.flush()
        for sec in identified:
            db.add(
                DocumentSection(
                    report_id=report.id,
                    section_type=sec.section_type,
                    title=sec.title,
                    start_page=sec.start_page,
                    end_page=sec.end_page,
                    extraction_quality=sec.extraction_quality,
                    word_count=sec.word_count,
                    text_content=sec.text_content,
                    tables_json=sec.tables_json,
                )
            )
        job.report_id = report.id
        job.status = "completed"
        job.progress_pct = 100
        job.stage_message = f"Ready (Report #{report.id}, {report.page_count}p, q={report.extraction_quality_score:.2f})"
        job.updated_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        logger.exception("Async upload job %d failed: %s", job_id, exc)
        db.rollback()
        failed_job = db.get(UploadJob, job_id)
        if failed_job:
            failed_job.status = "failed"
            failed_job.stage_message = "Extraction failed — ready for retry."
            failed_job.error_message = str(exc)[:800]
            failed_job.updated_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()


@router.post("/reports/upload-async", response_model=UploadJobOut, status_code=status.HTTP_202_ACCEPTED)
async def upload_report_async(
    background_tasks: BackgroundTasks,
    company_id: int | None = Form(default=None),
    fiscal_year: str = Form(default="", max_length=30),
    filing_date: str | None = Form(default=None),
    auto_create_company: bool = Form(default=True),
    reuse_if_exists: bool = Form(default=True),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Queue an annual report PDF for asynchronous extraction with duplicate detection and automatic reuse."""
    if company_id is not None and not db.get(Company, company_id):
        raise HTTPException(status_code=404, detail="Selected company not found.")
    if company_id is None and not auto_create_company:
        raise HTTPException(status_code=400, detail="Select a company or enable automatic company identification.")

    raw_bytes, safe_name, file_hash = await validate_and_read_pdf(file)
    existing = db.scalar(
        select(AnnualReport).options(joinedload(AnnualReport.company)).where(AnnualReport.file_hash == file_hash)
    )
    if existing:
        owner_name = existing.company.name if existing.company else f"Company #{existing.company_id}"
        # Automatic transparent reuse when same company or auto-identify mode is selected (Capability 2)
        if reuse_if_exists and (company_id is None or company_id == existing.company_id):
            reused_job = UploadJob(
                company_id=existing.company_id,
                report_id=existing.id,
                fiscal_year=existing.fiscal_year,
                filing_date=existing.filing_date,
                file_name=existing.file_name,
                file_path=existing.file_path,
                file_hash=existing.file_hash,
                file_size_bytes=existing.file_size_bytes,
                status="completed",
                progress_pct=100,
                stage_message=(
                    f"Reused existing stored Report #{existing.id} for {owner_name} ({existing.fiscal_year}) — "
                    "SHA-256 deduplicated without creating duplicate database records."
                ),
                auto_create_company=auto_create_company,
            )
            db.add(reused_job)
            db.commit()
            db.refresh(reused_job)
            return reused_job

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "code": "DUPLICATE_PDF",
                "message": (
                    f"Duplicate PDF detected under another entity: matches Report #{existing.id} "
                    f"({owner_name}, {existing.fiscal_year}, '{existing.file_name}')."
                ),
                "existing_report_id": existing.id,
                "existing_company_id": existing.company_id,
                "existing_company_name": owner_name,
                "existing_fiscal_year": existing.fiscal_year,
                "existing_file_name": existing.file_name,
                "existing_file_hash": existing.file_hash,
            },
        )

    stored_name = f"{uuid.uuid4().hex}_{safe_name}"
    dest = settings.upload_dir / stored_name
    dest.write_bytes(raw_bytes)

    clean_filing = filing_date.strip() if filing_date and filing_date.strip() else None
    job = UploadJob(
        company_id=company_id,
        fiscal_year=fiscal_year.strip() or "Auto-detect",
        filing_date=clean_filing,
        file_name=safe_name,
        file_path=str(dest),
        file_hash=file_hash,
        file_size_bytes=len(raw_bytes),
        status="queued",
        progress_pct=5,
        stage_message="Validated PDF signature & SHA-256; queued for hybrid extraction.",
        auto_create_company=auto_create_company,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(_process_upload_job_worker, job.id)
    return job


@router.get("/upload-jobs/{job_id}", response_model=UploadJobOut)
def get_upload_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(UploadJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Upload job not found.")
    return job


@router.post("/upload-jobs/{job_id}/retry", response_model=UploadJobOut)
def retry_upload_job(job_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    job = db.get(UploadJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Upload job not found.")
    if job.status not in {"failed", "queued"}:
        raise HTTPException(status_code=400, detail=f"Job #{job_id} cannot be retried in state '{job.status}'.")
    job.status = "queued"
    job.progress_pct = 5
    job.error_message = ""
    job.stage_message = "Re-queued by user for retry."
    job.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(_process_upload_job_worker, job.id)
    return job


@router.post("/analyses/compare", response_model=AnalysisRunDetailOut, status_code=status.HTTP_201_CREATED)
def compare_reports(payload: CompareRequest, db: Session = Depends(get_db)):
    if payload.previous_report_id == payload.current_report_id:
        raise HTTPException(status_code=400, detail="Previous and current report IDs must be different.")

    company = db.get(Company, payload.company_id)
    if not company:
        raise HTTPException(status_code=404, detail="Company not found.")

    prev_report = db.scalar(
        select(AnnualReport)
        .options(joinedload(AnnualReport.sections))
        .where(AnnualReport.id == payload.previous_report_id)
    )
    curr_report = db.scalar(
        select(AnnualReport)
        .options(joinedload(AnnualReport.sections))
        .where(AnnualReport.id == payload.current_report_id)
    )
    if not prev_report or not curr_report:
        raise HTTPException(status_code=404, detail="One or both specified annual reports were not found.")
    if prev_report.company_id != company.id or curr_report.company_id != company.id:
        raise HTTPException(
            status_code=400,
            detail="Both annual reports must belong to the specified company.",
        )

    # Validate CIN/legal-name match between both reports, chronological FY order, and compatible reporting scopes
    compat_errors = validate_comparison_compatibility(
        company_name=company.name,
        prev_meta=prev_report.detected_metadata_json or {},
        curr_meta=curr_report.detected_metadata_json or {},
        prev_fy=prev_report.fiscal_year,
        curr_fy=curr_report.fiscal_year,
        prev_scope=prev_report.statement_scope,
        curr_scope=curr_report.statement_scope,
    )
    if compat_errors:
        raise HTTPException(status_code=400, detail=" | ".join(compat_errors))

    try:
        run = _execute_and_persist_analysis(db, company, prev_report, curr_report)
        return get_analysis(run.id, db)
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception(
            "Comparison failed for company_id=%d prev_report=%d curr_report=%d: %s",
            company.id,
            prev_report.id,
            curr_report.id,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=(
                f"Forensic comparison failed cleanly during analysis ({type(exc).__name__}). "
                "Database transaction rolled back; no incomplete or duplicate analysis records were saved. "
                "Verify report readability or inspect backend logs for the full traceback."
            ),
        ) from exc


@router.get("/analyses", response_model=list[AnalysisRunSummaryOut])
def list_analyses(db: Session = Depends(get_db)):
    runs = db.scalars(
        select(AnalysisRun)
        .options(
            joinedload(AnalysisRun.company),
            joinedload(AnalysisRun.previous_report),
            joinedload(AnalysisRun.current_report),
            joinedload(AnalysisRun.flags),
        )
        .order_by(AnalysisRun.created_at.desc())
    ).unique().all()
    return [_to_summary(r) for r in runs]


@router.get("/analyses/{analysis_id}", response_model=AnalysisRunDetailOut)
def get_analysis(analysis_id: int, db: Session = Depends(get_db)):
    run = db.scalar(
        select(AnalysisRun)
        .options(
            joinedload(AnalysisRun.company),
            joinedload(AnalysisRun.previous_report),
            joinedload(AnalysisRun.current_report),
            joinedload(AnalysisRun.flags),
            joinedload(AnalysisRun.metrics),
            joinedload(AnalysisRun.line_items),
        )
        .where(AnalysisRun.id == analysis_id)
    )
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found.")

    summary = _to_summary(run)
    return AnalysisRunDetailOut(
        **summary.model_dump(),
        section_diffs_json=run.section_diffs_json,
        model_comparison_json=run.model_comparison_json,
        summary=run.summary,
        flags=run.flags,
        metrics=run.metrics,
        line_items=run.line_items,
    )


@router.get("/analyses/{analysis_id}/export")
def export_analysis_report(
    analysis_id: int,
    format: str = "markdown",
    db: Session = Depends(get_db),
):
    """Export a complete evidence-backed Forensic Analysis Dossier as Markdown, HTML, or JSON."""
    detail = get_analysis(analysis_id, db)
    company = db.get(Company, detail.company_id)
    fmt = format.lower().strip()

    if fmt == "json":
        payload_bytes = detail.model_dump_json(indent=2).encode("utf-8")
        return Response(
            content=payload_bytes,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="forensic_report_{analysis_id}.json"'},
        )

    dims = (detail.model_comparison_json or {}).get("risk_dimensions", {})
    md_lines = [
        f"# Forensic Diff Engine — Analysis Report #{detail.id}",
        f"**Company:** {detail.company_name}  ",
        f"**CIN / Exchanges:** {company.cin or 'N/A'} | BSE: {company.bse_code or '-'} | NSE: {company.nse_symbol or '-'}  ",
        f"**Period Compared:** {detail.previous_fiscal_year} vs {detail.current_fiscal_year}  ",
        f"**Detected / Active Sector Profile:** {detail.sector_profile_used}  ",
        f"**Composite Warning Score:** {detail.overall_score:.1f} / 100 (`{detail.risk_band}`)  ",
        f"**Financial Coverage:** {(detail.financial_data_coverage * 100):.1f}% | **Extraction Confidence:** {(detail.extraction_confidence * 100):.1f}%  ",
        "",
        "> **Methodological Disclaimer:** Scores measure warning-signal concentration and disclosure shifts across annual reports. They do NOT represent calibrated probabilities of corporate fraud.",
        "",
        "## Category & Risk Dimension Breakdown",
        "| Analytical Category | Score (0–100) |",
        "|---|---:|",
        *[f"| {k.replace('_', ' ').title()} | {v:.1f} |" for k, v in detail.category_scores_json.items()],
        "",
        "| Risk Dimension | Score (0–100) |",
        "|---|---:|",
        *[f"| {k.replace('_', ' ').title()} | {float(v):.1f} |" for k, v in dims.items()],
        "",
        "## Financial Ratio & Provenance Summary",
        "| Metric | Previous | Current | YoY % | Status | Conf (P/C) |",
        "|---|---:|---:|---:|---|---|",
        *[
            f"| {m.metric_name} ({m.unit}) | "
            f"{f'{m.previous_value:.2f}' if m.previous_value is not None else 'N/A'} | "
            f"{f'{m.current_value:.2f}' if m.current_value is not None else 'N/A'} | "
            f"{f'{m.pct_change:+.1f}%' if m.pct_change is not None else '—'} | "
            f"{m.status} | {m.previous_confidence:.2f}/{m.current_confidence:.2f} |"
            for m in detail.metrics
        ],
        "",
        "## Evidence-Backed Forensic Warnings",
    ]
    for f in detail.flags:
        md_lines.extend(
            [
                f"### [{f.severity.upper()}] {f.title} (+{f.score_contribution:.1f} pts)",
                f"- **Category / Section:** {f.category} ({f.section_name}) | **Pages:** Curr p.{f.page_number or 'N/A'} / Prev p.{f.previous_page_number or 'N/A'} | **Confidence:** {f.confidence_level}",
                f"- **Previous Year Evidence:** {f.previous_observation}",
                f"- **Current Year Evidence:** {f.current_observation}",
                f"- **Change Explanation:** {f.change_explanation}",
                f"- **Financial Relevance:** {f.financial_relevance or 'Direct financial/governance materiality.'}",
                f"- **Recommended Analyst Verification:** {f.recommended_verification or 'Inspect full note disclosure and statutory filings.'}",
                "",
            ]
        )
    md_text = "\n".join(md_lines)
    if fmt == "html":
        escaped = html.escape(md_text).replace("\n", "<br>\n")
        html_doc = f"<!doctype html><html><head><meta charset='utf-8'><title>Forensic Report #{analysis_id}</title><style>body{{font-family:system-ui,sans-serif;max-width:960px;margin:2rem auto;padding:1rem;background:#0f172a;color:#e2e8f0;line-height:1.5;}}</style></head><body><pre style='white-space:pre-wrap;font-family:inherit;'>{escaped}</pre></body></html>"
        return Response(
            content=html_doc.encode("utf-8"),
            media_type="text/html",
            headers={"Content-Disposition": f'attachment; filename="forensic_report_{analysis_id}.html"'},
        )
    return Response(
        content=md_text.encode("utf-8"),
        media_type="text/markdown",
        headers={"Content-Disposition": f'attachment; filename="forensic_report_{analysis_id}.md"'},
    )


@router.post("/demo/seed")
def seed_demo_dataset(db: Session = Depends(get_db)):
    """Generate and run clearly labeled demonstration sample PDFs if not yet seeded."""
    from app.core.security import compute_sha256

    paths = generate_demo_report_pair(settings.sample_demo_dir)
    created_runs: list[int] = []

    pairs = [
        (
            "Horizon Housing Finance Ltd. (DEMO SAMPLE)",
            "Housing Finance",
            "distressed",
            "DEMO_STRESSED",
            paths["stressed_prev"],
            paths["stressed_curr"],
        ),
        (
            "Prudent National Housing Finance Ltd. (DEMO PEER)",
            "Housing Finance",
            "healthy",
            "DEMO_HEALTHY",
            paths["healthy_prev"],
            paths["healthy_curr"],
        ),
    ]

    for comp_name, sector, status_label, sym, p_path, c_path in pairs:
        company = db.scalar(select(Company).where(Company.name == comp_name))
        if not company:
            company = Company(
                name=comp_name,
                sector=sector,
                nse_symbol=sym,
                is_historical_case=False,
                distress_status=status_label,
                notes="Clearly labeled synthetic demonstration sample PDFs.",
            )
            db.add(company)
            db.commit()
            db.refresh(company)

        p_bytes = p_path.read_bytes()
        c_bytes = c_path.read_bytes()
        p_hash = compute_sha256(p_bytes)
        c_hash = compute_sha256(c_bytes)

        prev_rep = db.scalar(select(AnnualReport).options(joinedload(AnnualReport.sections)).where(AnnualReport.file_hash == p_hash))
        if not prev_rep:
            prev_rep = _persist_extracted_report(
                db, company, "FY 2017-18", "2018-07-15", p_path.name, p_path, p_hash, len(p_bytes), is_demo_sample=True
            )
            prev_rep = db.scalar(select(AnnualReport).options(joinedload(AnnualReport.sections)).where(AnnualReport.id == prev_rep.id))

        curr_rep = db.scalar(select(AnnualReport).options(joinedload(AnnualReport.sections)).where(AnnualReport.file_hash == c_hash))
        if not curr_rep:
            curr_rep = _persist_extracted_report(
                db, company, "FY 2018-19", "2019-07-18", c_path.name, c_path, c_hash, len(c_bytes), is_demo_sample=True
            )
            curr_rep = db.scalar(select(AnnualReport).options(joinedload(AnnualReport.sections)).where(AnnualReport.id == curr_rep.id))

        existing_run = db.scalar(
            select(AnalysisRun).where(
                AnalysisRun.company_id == company.id,
                AnalysisRun.previous_report_id == prev_rep.id,
                AnalysisRun.current_report_id == curr_rep.id,
            )
        )
        if not existing_run:
            run = _execute_and_persist_analysis(db, company, prev_rep, curr_rep)
            created_runs.append(run.id)
        else:
            created_runs.append(existing_run.id)

    return {"status": "seeded", "analysis_run_ids": created_runs}


@router.get("/backtesting/run")
def execute_backtesting():
    """Run chronological Leave-One-Company-Out backtest and model ablation evaluation."""
    return run_historical_backtest()


@router.get("/reports/{report_id}/pages/{page_number}/image")
def get_report_page_image(
    report_id: int,
    page_number: int,
    x0: float | None = None,
    y0: float | None = None,
    x1: float | None = None,
    y1: float | None = None,
    db: Session = Depends(get_db),
):
    """Render an original PDF page PNG with optional source-region highlight box (72-DPI PDF points)."""
    report = db.scalar(select(AnnualReport).where(AnnualReport.id == report_id))
    if not report or not report.file_path or not Path(report.file_path).exists():
        raise HTTPException(status_code=404, detail="Annual report PDF not found on disk.")
    if page_number < 1 or page_number > report.page_count:
        raise HTTPException(status_code=400, detail="Requested page number out of range.")

    import pypdfium2 as pdfium
    from PIL import ImageDraw

    pdf = pdfium.PdfDocument(report.file_path)
    try:
        scale = 2.0
        img = pdf[page_number - 1].render(scale=scale).to_pil().convert("RGBA")
        if None not in (x0, y0, x1, y1):
            overlay = img.copy()
            draw = ImageDraw.Draw(overlay, "RGBA")
            rx0 = max(0, (x0 - 6.0) * scale)  # type: ignore[operator]
            ry0 = max(0, (y0 - 3.0) * scale)  # type: ignore[operator]
            rx1 = min(img.width, (x1 + 6.0) * scale)  # type: ignore[operator]
            ry1 = min(img.height, (y1 + 3.0) * scale)  # type: ignore[operator]
            draw.rectangle([rx0, ry0, rx1, ry1], fill=(56, 189, 248, 55), outline=(244, 63, 94, 235), width=4)
            img = overlay
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="PNG")
        return Response(content=buf.getvalue(), media_type="image/png")
    finally:
        pdf.close()


@router.patch("/line-items/{item_id}/correct", response_model=FinancialLineItemOut)
def correct_line_item(
    item_id: int,
    payload: LineItemCorrectionRequest,
    db: Session = Depends(get_db),
):
    """Record an auditable analyst adjustment without overwriting original extracted evidence."""
    item = db.scalar(select(FinancialLineItem).where(FinancialLineItem.id == item_id))
    if not item:
        raise HTTPException(status_code=404, detail="Financial line item not found.")

    if not payload.analyst_note.strip():
        raise HTTPException(status_code=400, detail="Analyst audit note cannot be empty.")

    now_iso = datetime.now(timezone.utc).isoformat()
    history = list(item.correction_history_json or [])
    history.append(
        {
            "timestamp": now_iso,
            "original_normalized_crores": item.normalized_amount_crores,
            "previous_adjusted_crores": item.analyst_adjusted_amount_crores,
            "new_adjusted_amount_crores": round(payload.adjusted_amount_crores, 4),
            "corrected_unit": payload.corrected_unit,
            "corrected_canonical_field": payload.corrected_canonical_field,
            "corrected_reporting_scope": payload.corrected_reporting_scope,
            "analyst_note": payload.analyst_note.strip(),
        }
    )
    item.analyst_adjusted_amount_crores = round(payload.adjusted_amount_crores, 4)
    item.analyst_note = payload.analyst_note.strip()
    item.analyst_updated_at = datetime.now(timezone.utc)
    item.correction_history_json = history

    if payload.corrected_unit:
        item.original_unit = payload.corrected_unit.strip()
    if payload.corrected_canonical_field:
        target_field = payload.corrected_canonical_field.strip()
        if payload.save_to_knowledge_registry and item.original_label:
            db.add(
                KnowledgeRegistryEntry(
                    entry_type="terminology_mapping",
                    pattern_key=item.original_label.strip().lower(),
                    target_value=target_field,
                    statement_type=item.statement_type,
                    sector_key="general",
                    version=1,
                    is_active=True,
                    source="human_verified",
                    provenance_note=f"Promoted from Analyst HITL Line Item #{item.id}: {payload.analyst_note.strip()}",
                )
            )
        item.canonical_field = target_field
    if payload.corrected_reporting_scope:
        item.reporting_basis = payload.corrected_reporting_scope.strip()

    db.commit()
    db.refresh(item)
    return item


@router.post("/analyses/{analysis_id}/recalculate", response_model=AnalysisRunDetailOut)
def recalculate_analysis_with_hitl_corrections(analysis_id: int, db: Session = Depends(get_db)):
    """Recompute affected financial metrics using verified analyst HITL overrides without re-OCRing PDFs."""
    run = db.scalar(
        select(AnalysisRun)
        .options(
            joinedload(AnalysisRun.company),
            joinedload(AnalysisRun.previous_report),
            joinedload(AnalysisRun.current_report),
            joinedload(AnalysisRun.line_items),
            joinedload(AnalysisRun.metrics),
        )
        .where(AnalysisRun.id == analysis_id)
    )
    if not run:
        raise HTTPException(status_code=404, detail="Analysis run not found.")

    from app.services.financial_analyzer import _compute_single_year_ratio
    from app.services.financial_extractor import ExtractedLineItem, StatementExtractionBundle

    prev_bundle = StatementExtractionBundle(run.company.name, run.previous_report.fiscal_year, run.previous_report.statement_scope, "INR Crores")
    curr_bundle = StatementExtractionBundle(run.company.name, run.current_report.fiscal_year, run.current_report.statement_scope, "INR Crores")

    for li in run.line_items:
        effective_val = li.analyst_adjusted_amount_crores if li.analyst_adjusted_amount_crores is not None else li.normalized_amount_crores
        effective_conf = 1.0 if li.analyst_adjusted_amount_crores is not None else li.extraction_confidence
        ext = ExtractedLineItem(
            company_name=li.company_name,
            fiscal_year=li.fiscal_year,
            statement_type=li.statement_type,
            reporting_basis=li.reporting_basis,
            original_label=li.original_label,
            canonical_field=li.canonical_field,
            original_amount=li.original_amount,
            original_unit=li.original_unit,
            normalized_amount_crores=effective_val,
            pdf_page_number=li.pdf_page_number,
            table_row_index=li.table_row_index,
            table_col_index=li.table_col_index,
            column_header=li.column_header,
            extraction_method=f"{li.extraction_method}_hitl" if li.analyst_adjusted_amount_crores is not None else li.extraction_method,
            extraction_confidence=effective_conf,
        )
        if li.fiscal_year == run.previous_report.fiscal_year:
            prev_bundle.items[li.canonical_field] = ext
        else:
            curr_bundle.items[li.canonical_field] = ext

    sector = resolve_sector_profile(run.sector_profile_used or run.company.sector)
    for m_row in run.metrics:
        pv, p_st, p_rsn, p_c, p_p, p_f = _compute_single_year_ratio(m_row.metric_name, prev_bundle, sector)
        cv, c_st, c_rsn, c_c, c_p, c_f = _compute_single_year_ratio(m_row.metric_name, curr_bundle, sector)
        m_row.previous_value = pv
        m_row.current_value = cv
        m_row.previous_confidence = p_c
        m_row.current_confidence = c_c
        m_row.provenance_json = {"previous_inputs": p_p, "current_inputs": c_p, "formula": c_f or p_f}
        if pv is not None and cv is not None:
            m_row.abs_change = round(cv - pv, 2)
            m_row.pct_change = round(((cv - pv) / abs(pv)) * 100.0, 2) if abs(pv) >= 0.05 else None
            m_row.status = "recalculated_hitl"
            m_row.status_reason = "Recalculated transparently from Human-in-the-Loop verified financial figures."
        elif p_st != "ok" or c_st != "ok":
            m_row.status = c_st if c_st != "ok" else p_st
            m_row.status_reason = c_rsn or p_rsn

    valid_cnt = sum(1 for m in run.metrics if m.previous_value is not None and m.current_value is not None)
    app_cnt = sum(1 for m in run.metrics if m.status != "not_applicable")
    run.financial_data_coverage = round(valid_cnt / max(app_cnt, 1), 3)
    db.commit()
    return get_analysis(run.id, db)


def _run_compare_job_worker(job_id: int) -> None:
    db = db_session.SessionLocal()
    try:
        job = db.get(ComparisonJob, job_id)
        if not job or job.cancel_requested:
            if job:
                job.status = "cancelled"
                job.stage_message = "Cancelled before execution."
                db.commit()
            return
        job.status = "processing"
        job.progress_pct = 20
        job.stage_message = "Loading reports, cached pages, and ontology mappings..."
        job.updated_at = datetime.now(timezone.utc)
        db.commit()

        company = db.get(Company, job.company_id)
        prev_r = db.scalar(select(AnnualReport).options(joinedload(AnnualReport.sections)).where(AnnualReport.id == job.previous_report_id))
        curr_r = db.scalar(select(AnnualReport).options(joinedload(AnnualReport.sections)).where(AnnualReport.id == job.current_report_id))
        if not company or not prev_r or not curr_r:
            raise ValueError("Target company or annual reports missing.")

        db.refresh(job)
        if job.cancel_requested:
            job.status = "cancelled"
            job.stage_message = "Cancelled by analyst checkpoint."
            db.commit()
            return

        job.progress_pct = 55
        job.stage_message = "Running adaptive financial recovery, reconciliation & 6 forensic modules..."
        job.updated_at = datetime.now(timezone.utc)
        db.commit()

        run = _execute_and_persist_analysis(db, company, prev_r, curr_r)
        job.analysis_run_id = run.id
        job.status = "completed"
        job.progress_pct = 100
        job.stage_message = f"Completed Run #{run.id} (Score {run.overall_score:.1f}/100, Coverage {run.financial_data_coverage*100:.0f}%)"
        job.updated_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as exc:
        logger.exception("Async comparison job %d failed: %s", job_id, exc)
        db.rollback()
        failed = db.get(ComparisonJob, job_id)
        if failed:
            failed.status = "failed"
            failed.error_message = f"{type(exc).__name__}: {str(exc)[:600]}"
            failed.stage_message = "Comparison failed cleanly — rolled back; ready for retry."
            failed.updated_at = datetime.now(timezone.utc)
            db.commit()
    finally:
        db.close()


@router.post("/analyses/compare-async", response_model=ComparisonJobOut, status_code=status.HTTP_202_ACCEPTED)
def compare_reports_async(payload: CompareRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    """Queue an asynchronous report comparison job with checkpoint progress, recovery tracking, and cancellation."""
    if payload.previous_report_id == payload.current_report_id:
        raise HTTPException(status_code=400, detail="Previous and current report IDs must be different.")
    company = db.get(Company, payload.company_id)
    prev_r = db.get(AnnualReport, payload.previous_report_id)
    curr_r = db.get(AnnualReport, payload.current_report_id)
    if not company or not prev_r or not curr_r:
        raise HTTPException(status_code=404, detail="Company or reports not found.")
    if prev_r.company_id != company.id or curr_r.company_id != company.id:
        raise HTTPException(status_code=400, detail="Both annual reports must belong to the specified company.")
    compat_errors = validate_comparison_compatibility(
        company_name=company.name,
        prev_meta=prev_r.detected_metadata_json or {},
        curr_meta=curr_r.detected_metadata_json or {},
        prev_fy=prev_r.fiscal_year,
        curr_fy=curr_r.fiscal_year,
        prev_scope=prev_r.statement_scope,
        curr_scope=curr_r.statement_scope,
    )
    if compat_errors:
        raise HTTPException(status_code=400, detail=" | ".join(compat_errors))

    job = ComparisonJob(
        company_id=company.id,
        previous_report_id=prev_r.id,
        current_report_id=curr_r.id,
        status="queued",
        progress_pct=5,
        stage_message="Validated compatibility; queued for adaptive extraction & reconciliation.",
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(_run_compare_job_worker, job.id)
    return job


@router.get("/compare-jobs/{job_id}", response_model=ComparisonJobOut)
def get_compare_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(ComparisonJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Comparison job not found.")
    return job


@router.post("/compare-jobs/{job_id}/cancel", response_model=ComparisonJobOut)
def cancel_compare_job(job_id: int, db: Session = Depends(get_db)):
    job = db.get(ComparisonJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Comparison job not found.")
    if job.status in {"completed", "failed", "cancelled"}:
        return job
    job.cancel_requested = True
    job.status = "cancelled"
    job.stage_message = "Cancellation requested by analyst."
    job.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    return job


@router.post("/compare-jobs/{job_id}/retry", response_model=ComparisonJobOut)
def retry_compare_job(job_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    job = db.get(ComparisonJob, job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Comparison job not found.")
    if job.status not in {"failed", "cancelled", "queued"}:
        raise HTTPException(status_code=400, detail=f"Job #{job_id} cannot be retried in state '{job.status}'.")
    job.cancel_requested = False
    job.status = "queued"
    job.progress_pct = 5
    job.error_message = ""
    job.stage_message = "Re-queued by analyst for retry."
    job.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(job)
    background_tasks.add_task(_run_compare_job_worker, job.id)
    return job
