"""SQLAlchemy database engine and session management."""

from collections.abc import Generator
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    """Declarative base for ORM models."""


def _make_engine(db_url: str):
    connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}
    eng = create_engine(db_url, connect_args=connect_args, future=True)
    if db_url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()
    return eng


settings.data_dir.mkdir(parents=True, exist_ok=True)
settings.upload_dir.mkdir(parents=True, exist_ok=True)
settings.processed_dir.mkdir(parents=True, exist_ok=True)

engine = _make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    """Create all database tables and apply non-destructive column migrations for SQLite."""
    from sqlalchemy import text
    from app.models import db_models  # noqa: F401

    Base.metadata.create_all(bind=engine)

    # Non-destructive SQLite schema evolution to preserve existing stored records
    migrations: dict[str, list[tuple[str, str]]] = {
        "companies": [
            ("cin", "VARCHAR(30)"),
            ("industry_auto_detected", "BOOLEAN NOT NULL DEFAULT 0"),
            ("sector_confidence", "FLOAT NOT NULL DEFAULT 0.0"),
        ],
        "annual_reports": [
            ("processing_status", "VARCHAR(30) NOT NULL DEFAULT 'ready'"),
            ("processing_progress", "INTEGER NOT NULL DEFAULT 100"),
            ("processing_stage", "VARCHAR(120) NOT NULL DEFAULT 'completed'"),
            ("processing_error", "TEXT NOT NULL DEFAULT ''"),
            ("detected_metadata_json", "JSON NOT NULL DEFAULT '{}'"),
        ],
        "forensic_flags": [
            ("financial_relevance", "TEXT NOT NULL DEFAULT ''"),
            ("recommended_verification", "TEXT NOT NULL DEFAULT ''"),
        ],
        "analysis_runs": [
            ("financial_data_coverage", "FLOAT NOT NULL DEFAULT 0.0"),
            ("financial_extraction_confidence", "FLOAT NOT NULL DEFAULT 0.0"),
            ("insufficient_evidence_categories", "JSON NOT NULL DEFAULT '[]'"),
            ("sector_profile_used", "VARCHAR(60) NOT NULL DEFAULT 'general'"),
        ],
        "financial_metrics": [
            ("status", "VARCHAR(40) NOT NULL DEFAULT 'missing_data'"),
            ("status_reason", "TEXT NOT NULL DEFAULT ''"),
            ("formula_description", "VARCHAR(255) NOT NULL DEFAULT ''"),
            ("previous_confidence", "FLOAT NOT NULL DEFAULT 0.0"),
            ("current_confidence", "FLOAT NOT NULL DEFAULT 0.0"),
            ("provenance_json", "JSON NOT NULL DEFAULT '{}'"),
        ],
        "financial_line_items": [
            ("raw_ocr_text", "TEXT NOT NULL DEFAULT ''"),
            ("bbox_json", "JSON"),
            ("alternative_candidates_json", "JSON NOT NULL DEFAULT '[]'"),
            ("validation_checks_json", "JSON NOT NULL DEFAULT '[]'"),
            ("analyst_adjusted_amount_crores", "FLOAT"),
            ("analyst_note", "TEXT NOT NULL DEFAULT ''"),
            ("analyst_updated_at", "DATETIME"),
            ("correction_history_json", "JSON NOT NULL DEFAULT '[]'"),
        ],
    }
    with engine.begin() as conn:
        for table_name, cols in migrations.items():
            existing_cols = {
                row[1] for row in conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
            }
            for col_name, col_def in cols:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a scoped SQLAlchemy session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
