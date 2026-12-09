"""Application configuration using Pydantic settings."""

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BASE_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Centralized configuration for the Forensic Diff Engine."""

    app_name: str = "Forensic Diff Engine"
    app_version: str = "1.0.0"
    api_prefix: str = "/api/v1"
    debug: bool = False

    base_dir: Path = BASE_DIR
    data_dir: Path = BASE_DIR / "data"
    upload_dir: Path = BASE_DIR / "data" / "annual_reports"
    processed_dir: Path = BASE_DIR / "data" / "processed"
    sample_demo_dir: Path = BASE_DIR / "data" / "sample_demo"
    db_path: Path = BASE_DIR / "data" / "forensic_diff.sqlite"

    max_upload_size_bytes: int = 100 * 1024 * 1024  # 100 MB
    min_extraction_quality: float = 0.45
    scanned_text_threshold_chars_per_page: int = 80

    # Embedding model name (loaded lazily; falls back to TF-IDF offline)
    sentence_transformer_model: str = "all-MiniLM-L6-v2"
    enable_dense_embeddings: bool = True

    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ]

    model_config = SettingsConfigDict(env_prefix="FORENSIC_", extra="ignore")

    @property
    def database_url(self) -> str:
        """Return SQLite SQLAlchemy URL."""
        return f"sqlite:///{self.db_path.as_posix()}"


settings = Settings()
