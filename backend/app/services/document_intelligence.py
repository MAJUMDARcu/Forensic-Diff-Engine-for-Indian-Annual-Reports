"""Hybrid document page classifier, OpenCV image preprocessor, table grid detector, and cell-level OCR recovery."""

from dataclasses import dataclass, field
from pathlib import Path
import re
import shutil

import cv2
import numpy as np
import pypdfium2 as pdfium

from app.core.logging_config import logger

try:
    from rapidocr import RapidOCR as _RapidOCRClass
except ImportError:  # pragma: no cover
    _RapidOCRClass = None

_RAPIDOCR_ENGINE = None

# Heuristic tokens characteristic of broken embedded OCR (Adobe PaperCapture / legacy Tesseract scans)
OCR_ARTIFACT_TOKEN_RE = re.compile(
    r"[~{}|]|"
    r"^[.,;:]{2,}|"
    r"[A-Za-z][0-9$&_?!][A-Za-z]|"
    r"\d[A-Za-z$&_?!]\d|"
    r"[A-Za-z]+[,:;][A-Za-z]+|"
    r"\b(?:flnanc|tlsh|t\.1sh|liabilft|st_atement|llabilities|totai|nates)\b",
    re.I,
)


def is_rapidocr_available() -> bool:
    return _RapidOCRClass is not None


def is_tesseract_available() -> bool:
    return shutil.which("tesseract") is not None


def get_rapidocr():
    global _RAPIDOCR_ENGINE
    if _RapidOCRClass is None:
        return None
    if _RAPIDOCR_ENGINE is None:
        try:
            _RAPIDOCR_ENGINE = _RapidOCRClass()
        except Exception as exc:  # pragma: no cover
            logger.warning("RapidOCR initialization failed: %s", exc)
            _RAPIDOCR_ENGINE = False
    return None if _RAPIDOCR_ENGINE is False else _RAPIDOCR_ENGINE


@dataclass
class PageClassification:
    """Automatic classification of a PDF page's extraction characteristics."""

    page_number: int
    page_type: str  # native_text | mixed_content | scanned | low_quality_ocr_scan
    char_count: int
    word_count: int
    image_count: int
    ocr_noise_ratio: float
    embedded_quality: float
    should_run_ocr: bool
    recommended_dpi: int
    reasons: list[str] = field(default_factory=list)


@dataclass
class OCRWordBox:
    """Single word/span bounding box in 72-DPI PDF point coordinates."""

    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    confidence: float = 0.85


@dataclass
class CellOCRCandidate:
    """Candidate reading produced by cell-level multi-variant OpenCV OCR."""

    method: str
    raw_text: str
    confidence: float
    edge_clip_warning: bool = False


def compute_ocr_noise_ratio(text: str) -> float:
    """Estimate fraction of tokens containing embedded-OCR garbling or digit/letter fusion."""
    if not text or not text.strip():
        return 1.0
    tokens = [t for t in re.split(r"\s+", text.strip()) if t]
    if not tokens:
        return 1.0
    noisy = 0
    for tok in tokens:
        if OCR_ARTIFACT_TOKEN_RE.search(tok):
            noisy += 1
        elif len(tok) >= 4 and sum(c.isalpha() for c in tok) > 0 and sum(c in ",.;:_~'`^" for c in tok) >= 2:
            noisy += 1
    return round(noisy / len(tokens), 4)


def classify_page_content(
    page_number: int,
    raw_text: str,
    image_count: int,
    force_statement_dpi: bool = False,
) -> PageClassification:
    """Classify a PDF page as native_text, mixed_content, scanned, low_quality_ocr_scan, or cid_corrupted."""
    clean = (raw_text or "").strip()
    char_count = len(clean)
    words = [w for w in re.split(r"\s+", clean) if len(w) >= 2]
    word_count = len(words)
    noise_ratio = compute_ocr_noise_ratio(clean)
    cid_count = len(re.findall(r"\(cid:\d+\)|\ufffd", clean))
    cid_ratio = (cid_count * 7) / max(char_count, 1)
    alnum_ratio = sum(1 for ch in clean if ch.isalnum() or ch.isspace()) / max(char_count, 1)
    reasons: list[str] = []

    if cid_count >= 3 or cid_ratio >= 0.04 or (char_count >= 40 and alnum_ratio < 0.42):
        reasons.append(
            f"Broken font encoding / CID glyphs detected ({cid_count} CID tokens, alnum_ratio={alnum_ratio:.2f}); rendering to image OCR."
        )
        return PageClassification(
            page_number=page_number,
            page_type="low_quality_ocr_scan",
            char_count=char_count,
            word_count=word_count,
            image_count=image_count,
            ocr_noise_ratio=max(noise_ratio, cid_ratio),
            embedded_quality=0.22,
            should_run_ocr=True,
            recommended_dpi=300,
            reasons=reasons,
        )

    if char_count < 80 or word_count < 15:
        if image_count > 0 or char_count < 20:
            reasons.append(f"Minimal embedded text ({char_count} chars, {image_count} image(s)).")
            return PageClassification(
                page_number=page_number,
                page_type="scanned",
                char_count=char_count,
                word_count=word_count,
                image_count=image_count,
                ocr_noise_ratio=noise_ratio,
                embedded_quality=0.15,
                should_run_ocr=True,
                recommended_dpi=300 if force_statement_dpi else 220,
                reasons=reasons,
            )

    if (image_count > 0 and noise_ratio >= 0.032) or (image_count == 0 and noise_ratio >= 0.14):
        reasons.append(
            f"Embedded text exhibits OCR corruption (noise_ratio={noise_ratio:.3f})."
        )
        return PageClassification(
            page_number=page_number,
            page_type="low_quality_ocr_scan",
            char_count=char_count,
            word_count=word_count,
            image_count=image_count,
            ocr_noise_ratio=noise_ratio,
            embedded_quality=max(0.25, round(1.0 - min(0.65, noise_ratio * 4.5), 3)),
            should_run_ocr=True,
            recommended_dpi=300 if force_statement_dpi else 220,
            reasons=reasons,
        )

    if image_count > 0:
        reasons.append("Clean embedded vector text coexists with embedded images/stamps.")
        return PageClassification(
            page_number=page_number,
            page_type="mixed_content",
            char_count=char_count,
            word_count=word_count,
            image_count=image_count,
            ocr_noise_ratio=noise_ratio,
            embedded_quality=round(max(0.75, 1.0 - noise_ratio * 2.0), 3),
            should_run_ocr=False,
            recommended_dpi=300 if force_statement_dpi else 200,
            reasons=reasons,
        )

    reasons.append("Clean native digital vector PDF text.")
    return PageClassification(
        page_number=page_number,
        page_type="native_text",
        char_count=char_count,
        word_count=word_count,
        image_count=image_count,
        ocr_noise_ratio=noise_ratio,
        embedded_quality=1.0,
        should_run_ocr=False,
        recommended_dpi=72,
        reasons=reasons,
    )


def render_page_bgr(pdf_path: Path, page_index: int, dpi: int = 300) -> tuple[np.ndarray, float]:
    """Render one PDF page to OpenCV BGR numpy array; returns `(bgr_image, scale_from_72dpi)`."""
    scale = dpi / 72.0
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        bmp = pdf[page_index].render(scale=scale)
        rgb = np.array(bmp.to_pil())
        return cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), scale
    finally:
        pdf.close()


def estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate page skew angle in degrees from dominant horizontal table rules/text lines."""
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180.0, threshold=140, minLineLength=140, maxLineGap=20)
    if lines is None:
        return 0.0
    angles: list[float] = []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        dx, dy = x2 - x1, y2 - y1
        if abs(dx) > abs(dy) * 4:
            ang = float(np.degrees(np.arctan2(dy, dx)))
            if abs(ang) < 5.0:
                angles.append(ang)
    return float(np.median(angles)) if angles else 0.0


def deskew_image(img: np.ndarray, angle: float) -> np.ndarray:
    """Rotate image to remove measured skew when skew exceeds 0.08 deg."""
    if abs(angle) < 0.08:
        return img
    h, w = img.shape[:2]
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    return cv2.warpAffine(img, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def preprocess_scan_image(bgr: np.ndarray, mode: str = "deskew_300dpi") -> tuple[np.ndarray, float]:
    """Apply OpenCV preprocessing pipeline (`deskew_300dpi`, `clahe_unsharp`, `adaptive_bin`, or `fast_raw`)."""
    if mode == "fast_raw":
        return bgr, 0.0
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    angle = estimate_skew_angle(gray)
    aligned = deskew_image(bgr, angle)
    if mode == "deskew_300dpi":
        return aligned, angle

    a_gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)
    if mode == "clahe_unsharp":
        clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
        enhanced = clahe.apply(a_gray)
        blur = cv2.GaussianBlur(enhanced, (0, 0), sigmaX=1.0)
        sharp = cv2.addWeighted(enhanced, 1.4, blur, -0.4, 0)
        return cv2.cvtColor(sharp, cv2.COLOR_GRAY2BGR), angle

    if mode == "adaptive_bin":
        den = cv2.fastNlMeansDenoising(a_gray, h=7)
        th = cv2.adaptiveThreshold(
            den, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 11
        )
        return cv2.cvtColor(th, cv2.COLOR_GRAY2BGR), angle

    return aligned, angle


def detect_table_boundaries(bgr: np.ndarray, scale: float) -> list[tuple[float, float, float, float]]:
    """Detect outer table bounding boxes in 72-DPI PDF points via morphological line projection."""
    gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
    inv = cv2.bitwise_not(gray)
    _, bw = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    h_len = max(int(bgr.shape[1] / 12), 40)
    v_len = max(int(bgr.shape[0] / 12), 40)
    h_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (h_len, 1))
    v_kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (1, v_len))
    h_lines = cv2.dilate(cv2.erode(bw, h_kernel, iterations=1), h_kernel, iterations=1)
    v_lines = cv2.dilate(cv2.erode(bw, v_kernel, iterations=1), v_kernel, iterations=1)
    grid = cv2.add(h_lines, v_lines)
    contours, _ = cv2.findContours(grid, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes: list[tuple[float, float, float, float]] = []
    min_area = (bgr.shape[0] * bgr.shape[1]) * 0.04
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if w * h >= min_area:
            boxes.append((x / scale, y / scale, (x + w) / scale, (y + h) / scale))
    return boxes


def run_ocr_on_image(bgr: np.ndarray, scale: float, unclip_ratio: float | None = None) -> tuple[list[OCRWordBox], str]:
    """Run RapidOCR on a preprocessed image and convert polygons to 72-DPI PDF point coordinates."""
    ocr = get_rapidocr()
    if ocr is None:
        return [], ""
    kwargs: dict = {"use_cls": False}
    if unclip_ratio is not None:
        kwargs["unclip_ratio"] = unclip_ratio
    res = ocr(bgr, **kwargs)
    boxes = getattr(res, "boxes", None)
    txts = getattr(res, "txts", None)
    scores = getattr(res, "scores", None)
    words: list[OCRWordBox] = []
    lines_out: list[str] = []
    if boxes is not None and txts is not None:
        for i, (box, txt) in enumerate(zip(boxes, txts)):
            clean_txt = str(txt).strip()
            if not clean_txt:
                continue
            xs = [pt[0] for pt in box]
            ys = [pt[1] for pt in box]
            conf = float(scores[i]) if scores is not None and i < len(scores) else 0.85
            words.append(
                OCRWordBox(
                    x0=float(min(xs)) / float(scale),
                    y0=float(min(ys)) / float(scale),
                    x1=float(max(xs)) / float(scale),
                    y1=float(max(ys)) / float(scale),
                    text=clean_txt,
                    confidence=round(float(min(conf, 0.96)), 3),
                )
            )
            lines_out.append(clean_txt)
    return words, "\n".join(lines_out)


def ocr_pdf_page_hybrid(
    pdf_path: Path,
    page_index: int,
    dpi: int = 300,
    mode: str = "deskew_300dpi",
) -> tuple[list[OCRWordBox], str, float, list[tuple[float, float, float, float]]]:
    """Render, OpenCV-preprocess (with 90/270-deg rotation recovery), detect table regions, and OCR one page."""
    bgr, scale = render_page_bgr(pdf_path, page_index, dpi=dpi)
    proc, skew_deg = preprocess_scan_image(bgr, mode=mode)
    table_boxes = detect_table_boundaries(proc, scale) if dpi >= 250 else []
    words, full_text = run_ocr_on_image(proc, scale)

    # Detect landscape / sideways scan ONLY on non-fast_raw passes where multiple detected glyphs are vertical
    if (
        mode != "fast_raw"
        and len(words) >= 3
        and (sum(1 for w in words if (w.y1 - w.y0) > (w.x1 - w.x0) * 1.35) / len(words)) > 0.55
    ):
        best_words, best_txt, best_proc = words, full_text, proc
        best_score = sum(len(w.text) for w in words if (w.x1 - w.x0) >= (w.y1 - w.y0))
        for rot_code in (cv2.ROTATE_90_COUNTERCLOCKWISE, cv2.ROTATE_90_CLOCKWISE):
            rot_img = cv2.rotate(proc, rot_code)
            r_words, r_txt = run_ocr_on_image(rot_img, scale)
            r_score = sum(len(w.text) for w in r_words if (w.x1 - w.x0) >= (w.y1 - w.y0))
            if r_score > best_score * 1.25 and len(r_words) >= 6:
                best_words, best_txt, best_proc, best_score = r_words, r_txt, rot_img, r_score
        if best_words is not words:
            words, full_text = best_words, best_txt
            if dpi >= 250:
                table_boxes = detect_table_boundaries(best_proc, scale)

    return words, full_text, skew_deg, table_boxes


def extract_cell_candidates_highres(
    pdf_path: Path,
    page_index: int,
    x0_pt: float,
    y0_pt: float,
    x1_pt: float,
    y1_pt: float,
    dpi: int = 380,
    rendered_page: tuple[np.ndarray, float] | None = None,
) -> list[CellOCRCandidate]:
    """Crop a padded cell ROI at high DPI and test multiple OpenCV variants to recover clipped/faint digits."""
    ocr = get_rapidocr()
    if ocr is None:
        return []
    bgr, scale = rendered_page if rendered_page is not None else render_page_bgr(pdf_path, page_index, dpi=dpi)
    h_img, w_img = bgr.shape[:2]
    px0 = max(0, int((x0_pt - 22.0) * scale))
    py0 = max(0, int((y0_pt - 6.0) * scale))
    px1 = min(w_img, int((x1_pt + 16.0) * scale))
    py1 = min(h_img, int((y1_pt + 6.0) * scale))
    if px1 <= px0 + 8 or py1 <= py0 + 6:
        return []

    crop = bgr[py0:py1, px0:px1]
    # Check whether left edge inside crop contains broken ink near a scanner crease
    gray_c = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    left_strip = gray_c[:, : min(crop.shape[1], int(14 * scale))]
    edge_clip_warning = bool(np.mean(left_strip < 195) > 0.02 and np.mean(left_strip < 140) < 0.05)

    # Pad border white so PP-OCRv6 detector never clips first/last digit
    padded = cv2.copyMakeBorder(crop, 18, 18, 28, 28, cv2.BORDER_CONSTANT, value=(255, 255, 255))

    # Multi-scale + OpenCV preprocessing variants: high-res 380dpi + pyramid 190dpi (bridges micro scan creases) + CLAHE + adaptive
    down_190 = cv2.resize(padded, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    variants: list[tuple[str, np.ndarray]] = [
        ("cell_raw_380dpi", padded),
        ("cell_190dpi_area", down_190),
    ]
    c_clahe, _ = preprocess_scan_image(padded, mode="clahe_unsharp")
    variants.append(("cell_clahe_unsharp", c_clahe))
    c_bin, _ = preprocess_scan_image(padded, mode="adaptive_bin")
    variants.append(("cell_adaptive_bin", c_bin))

    candidates: list[CellOCRCandidate] = []
    seen_texts: set[str] = set()
    for method_name, v_img in variants:
        res = ocr(v_img)
        txts = list(getattr(res, "txts", []) or [])
        scores = list(getattr(res, "scores", []) or [])
        if not txts:
            continue
        joined = " ".join(str(t).strip() for t in txts if str(t).strip())
        if not joined or joined in seen_texts:
            continue
        seen_texts.add(joined)
        conf = round(min(float(np.mean(scores)) if scores else 0.80, 0.93), 3)
        candidates.append(
            CellOCRCandidate(
                method=method_name,
                raw_text=joined,
                confidence=conf,
                edge_clip_warning=edge_clip_warning,
            )
        )
    return candidates
