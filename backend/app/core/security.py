"""Security, PDF validation, and untrusted input sanitization utilities."""

import hashlib
import re
from pathlib import Path
from fastapi import HTTPException, UploadFile, status
import pymupdf as fitz

from app.core.config import settings

PDF_MAGIC_BYTES = b"%PDF-"
SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def sanitize_filename(filename: str) -> str:
    """Return a filesystem-safe filename stripped of path traversal components."""
    base = Path(filename or "report.pdf").name
    cleaned = SAFE_FILENAME_RE.sub("_", base).strip("._")
    if not cleaned:
        cleaned = "report.pdf"
    if not cleaned.lower().endswith(".pdf"):
        cleaned = f"{cleaned}.pdf"
    return cleaned[:120]


def compute_sha256(data: bytes) -> str:
    """Compute SHA-256 hex digest for deduplication and integrity checks."""
    return hashlib.sha256(data).hexdigest()


async def validate_and_read_pdf(upload: UploadFile, max_bytes: int | None = None) -> tuple[bytes, str, str]:
    """Validate uploaded PDF extension, size, magic bytes, and structural readability.

    Treats all uploaded file metadata and bytes as untrusted input.
    Returns (raw_bytes, safe_filename, sha256_hash).
    """
    limit = max_bytes or settings.max_upload_size_bytes
    safe_name = sanitize_filename(upload.filename or "report.pdf")

    if upload.content_type and upload.content_type not in {
        "application/pdf",
        "application/octet-stream",
        "application/x-pdf",
    }:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported content type '{upload.content_type}'. Only PDF files are accepted.",
        )

    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await upload.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"PDF exceeds maximum allowed size of {limit // (1024 * 1024)} MB.",
            )
        chunks.append(chunk)

    raw = b"".join(chunks)
    if len(raw) < 16 or not raw.lstrip()[:5] == PDF_MAGIC_BYTES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid PDF file: missing %PDF- header signature.",
        )

    # Structural verification prevents truncated/corrupted/encrypted PDFs causing 500 downstream
    try:
        doc = fitz.open(stream=raw, filetype="pdf")
        try:
            if doc.is_encrypted:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="PDF is password-protected or encrypted; upload an unlocked statutory filing.",
                )
            if len(doc) == 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Corrupted or empty PDF: zero pages could be parsed.",
                )
            # Probe first page dict/text to fail fast on severely truncated streams without %%EOF/xref
            _ = doc[0].get_text("text")
        finally:
            doc.close()
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Corrupted or truncated PDF structure: unable to parse PDF stream ({exc}).",
        ) from exc

    return raw, safe_name, compute_sha256(raw)


def sanitize_untrusted_text(text: str) -> str:
    """Normalize extracted PDF text and strip control characters safely."""
    if not text:
        return ""
    # Strip ASCII control chars except newline and tab
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", " ", text)
    # Collapse excessive spaces per line while preserving paragraph structure
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in cleaned.splitlines()]
    return "\n".join(lines).strip()
