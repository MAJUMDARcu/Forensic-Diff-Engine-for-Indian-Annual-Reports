"""FastAPI route handlers for Forensic Diff Engine."""

from pathlib import Path
import uuid
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import settings
from app.core.logging_config import logger
from app.core.security import validate_and_read_pdf
from app.database.session import get_db
from app.models.db_models import (
    AnalysisRun,
    AnnualReport,
    Company,
    DocumentSection,
    FinancialMetric,
    ForensicFlag,
)
from app.models.schemas import (
    AnalysisRunDetailOut,
    AnalysisRunSummaryOut,
    AnnualReportDetailOut,
    AnnualReportOut,
    CompanyCreate,
    CompanyOut,
    CompareRequest,
    DashboardStatsOut,
)
from app.services.backtesting import run_historical_backtest
from app.services.pdf_extractor import extract_pdf_document
from app.services.sample_generator import generate_demo_report_pair
from app.services.scoring_engine import run_forensic_comparison
from app.services.section_classifier import IdentifiedSection, classify_sections

router = APIRouter()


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
    existing = db.scalar(select(AnnualReport).where(AnnualReport.file_hash == file_hash))
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate PDF detected (matches report ID {existing.id} for {existing.fiscal_year}).",
        )

    extraction = extract_pdf_document(file_path)
    identified = classify_sections(extraction.pages)

    report = AnnualReport(
        company_id=company.id,
        fiscal_year=fiscal_year,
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
        quality_warnings=extraction.quality_warnings,
        statement_scope=extraction.statement_scope,
        is_demo_sample=is_demo_sample,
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

    result = run_forensic_comparison(
        prev_sections_list=prev_secs,
        curr_sections_list=curr_secs,
        prev_quality=prev_report.extraction_quality_score,
        curr_quality=curr_report.extraction_quality_score,
        prev_scope=prev_report.statement_scope,
        curr_scope=curr_report.statement_scope,
    )

    run = AnalysisRun(
        company_id=company.id,
        previous_report_id=prev_report.id,
        current_report_id=curr_report.id,
        overall_score=result.overall_score,
        risk_band=result.risk_band,
        extraction_confidence=result.extraction_confidence,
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
                is_deterioration=m.is_deterioration,
                explanation=m.explanation,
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
        .order_by(AnalysisRun.created_at.desc())
    ).unique().all()

    all_flags = [f for r in runs for f in r.flags if not f.is_extraction_warning]
    high_flags = sum(1 for f in all_flags if f.severity in {"high", "critical"})
    mod_flags = sum(1 for f in all_flags if f.severity == "moderate")

    return DashboardStatsOut(
        total_companies=len(companies),
        total_reports=len(reports),
        total_analyses=len(runs),
        high_risk_flags=high_flags,
        moderate_risk_flags=mod_flags,
        recent_analyses=[_to_summary(r) for r in runs[:10]],
    )


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(db: Session = Depends(get_db)):
    return db.scalars(select(Company).order_by(Company.name)).all()


@router.post("/companies", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
def create_company(payload: CompanyCreate, db: Session = Depends(get_db)):
    existing = db.scalar(select(Company).where(Company.name == payload.name))
    if existing:
        raise HTTPException(status_code=409, detail=f"Company '{payload.name}' already exists.")
    company = Company(**payload.model_dump())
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

    run = _execute_and_persist_analysis(db, company, prev_report, curr_report)
    return get_analysis(run.id, db)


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
