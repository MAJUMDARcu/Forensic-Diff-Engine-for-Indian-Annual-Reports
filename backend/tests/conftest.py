"""Pytest configuration and isolated database/client fixtures."""

from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Ensure backend/ is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import settings
from app.database import session as db_session
from app.database.session import Base, get_db
from app.main import app


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch):
    """Create isolated SQLite database and storage directories per test."""
    db_file = tmp_path / "test_forensic.sqlite"
    upload_dir = tmp_path / "uploads"
    demo_dir = tmp_path / "demo"
    upload_dir.mkdir(parents=True, exist_ok=True)
    demo_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(settings, "upload_dir", upload_dir)
    monkeypatch.setattr(settings, "sample_demo_dir", demo_dir)
    monkeypatch.setattr(settings, "enable_dense_embeddings", False)

    engine = create_engine(
        f"sqlite:///{db_file.as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    TestingSessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)
    monkeypatch.setattr(db_session, "SessionLocal", TestingSessionLocal)
    Base.metadata.create_all(bind=engine)

    def _override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = _override_get_db
    with TestClient(app) as client:
        yield client, tmp_path
    app.dependency_overrides.clear()
    engine.dispose()
