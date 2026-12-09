"""SQLAlchemy ORM models for Forensic Diff Engine."""

from datetime import datetime, timezone
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Company(Base):
    """Corporate entity analyzed by the Forensic Diff Engine."""

    __tablename__ = "companies"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True, index=True)
    sector: Mapped[str] = mapped_column(String(120), nullable=False, default="Unknown")
    bse_code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    nse_symbol: Mapped[str | None] = mapped_column(String(30), nullable=True)
    is_historical_case: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    distress_status: Mapped[str] = mapped_column(String(40), default="unknown", nullable=False)
    distress_event_date: Mapped[str | None] = mapped_column(String(30), nullable=True)
    distress_event_type: Mapped[str] = mapped_column(String(60), default="none", nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    reports: Mapped[list["AnnualReport"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )
    analyses: Mapped[list["AnalysisRun"]] = relationship(
        back_populates="company", cascade="all, delete-orphan"
    )


class AnnualReport(Base):
    """Uploaded annual report PDF and extraction metadata."""

    __tablename__ = "annual_reports"
    __table_args__ = (UniqueConstraint("file_hash", name="uq_report_file_hash"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    fiscal_year: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    filing_date: Mapped[str | None] = mapped_column(String(30), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    file_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_scanned: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ocr_applied: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ocr_available: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    extraction_quality_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    quality_warnings: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    statement_scope: Mapped[str] = mapped_column(String(30), default="consolidated", nullable=False)
    is_demo_sample: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    company: Mapped["Company"] = relationship(back_populates="reports")
    sections: Mapped[list["DocumentSection"]] = relationship(
        back_populates="report", cascade="all, delete-orphan"
    )


class DocumentSection(Base):
    """Identified annual report section with page boundaries and extracted content."""

    __tablename__ = "document_sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    report_id: Mapped[int] = mapped_column(ForeignKey("annual_reports.id", ondelete="CASCADE"), nullable=False)
    section_type: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    start_page: Mapped[int] = mapped_column(Integer, nullable=False)
    end_page: Mapped[int] = mapped_column(Integer, nullable=False)
    extraction_quality: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    word_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    text_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tables_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)

    report: Mapped["AnnualReport"] = relationship(back_populates="sections")


class AnalysisRun(Base):
    """Year-over-year forensic comparison run."""

    __tablename__ = "analysis_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    company_id: Mapped[int] = mapped_column(ForeignKey("companies.id", ondelete="CASCADE"), nullable=False)
    previous_report_id: Mapped[int] = mapped_column(
        ForeignKey("annual_reports.id", ondelete="CASCADE"), nullable=False
    )
    current_report_id: Mapped[int] = mapped_column(
        ForeignKey("annual_reports.id", ondelete="CASCADE"), nullable=False
    )
    overall_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    risk_band: Mapped[str] = mapped_column(String(60), nullable=False)
    extraction_confidence: Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    is_low_quality_warning: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    category_scores_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    section_diffs_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    model_comparison_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    company: Mapped["Company"] = relationship(back_populates="analyses")
    previous_report: Mapped["AnnualReport"] = relationship(foreign_keys=[previous_report_id])
    current_report: Mapped["AnnualReport"] = relationship(foreign_keys=[current_report_id])
    flags: Mapped[list["ForensicFlag"]] = relationship(
        back_populates="analysis_run", cascade="all, delete-orphan"
    )
    metrics: Mapped[list["FinancialMetric"]] = relationship(
        back_populates="analysis_run", cascade="all, delete-orphan"
    )


class ForensicFlag(Base):
    """Evidence-backed forensic warning signal."""

    __tablename__ = "forensic_flags"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    analysis_run_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(60), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="moderate")
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    previous_observation: Mapped[str] = mapped_column(Text, nullable=False)
    current_observation: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_snippet: Mapped[str] = mapped_column(Text, nullable=False)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    previous_page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    section_name: Mapped[str] = mapped_column(String(120), nullable=False, default="General")
    change_explanation: Mapped[str] = mapped_column(Text, nullable=False)
    score_contribution: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    score_reason: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_level: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    alternative_explanations_json: Mapped[list] = mapped_column(JSON, default=list, nullable=False)
    is_extraction_warning: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    analysis_run: Mapped["AnalysisRun"] = relationship(back_populates="flags")


class FinancialMetric(Base):
    """Calculated financial ratio and year-over-year delta."""

    __tablename__ = "financial_metrics"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    analysis_run_id: Mapped[int] = mapped_column(
        ForeignKey("analysis_runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    metric_name: Mapped[str] = mapped_column(String(120), nullable=False)
    previous_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    current_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    abs_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    pct_change: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit: Mapped[str] = mapped_column(String(30), nullable=False, default="ratio")
    is_deterioration: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False, default="")

    analysis_run: Mapped["AnalysisRun"] = relationship(back_populates="metrics")
