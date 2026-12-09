"""Cross-year section matching and sentence-level forensic text comparator."""

from dataclasses import dataclass, field
import difflib
import re


SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(])|\n+")
PAGE_MARKER_RE = re.compile(r"^\[Page\s+(\d+)\]$")


@dataclass
class SentenceItem:
    """A normalized sentence annotated with its source PDF page number."""

    text: str
    page_number: int


@dataclass
class SectionDiffResult:
    """Comparison summary between previous-year and current-year matched sections."""

    section_type: str
    title: str
    previous_pages: str
    current_pages: str
    similarity_ratio: float
    added_sentences: list[SentenceItem] = field(default_factory=list)
    removed_sentences: list[SentenceItem] = field(default_factory=list)
    extraction_reliable: bool = True
    note: str = ""


def extract_sentences_with_pages(section_text: str, default_page: int = 1) -> list[SentenceItem]:
    """Split `[Page N]`-annotated section text into clean sentences with page numbers."""
    items: list[SentenceItem] = []
    current_page = default_page

    for block in section_text.splitlines():
        line = block.strip()
        if not line:
            continue
        marker = PAGE_MARKER_RE.match(line)
        if marker:
            current_page = int(marker.group(1))
            continue
        for sent in SENTENCE_SPLIT_RE.split(line):
            cleaned = re.sub(r"\s+", " ", sent).strip()
            if len(cleaned) >= 20:
                items.append(SentenceItem(text=cleaned, page_number=current_page))
    return items


def _normalize_for_match(text: str) -> str:
    """Normalize dates, punctuation, and numeric formatting for robust diff matching."""
    lowered = text.lower()
    lowered = re.sub(r"\b20\d{2}[-–]\d{2}\b", "<FY>", lowered)
    lowered = re.sub(r"\bmarch\s+31,\s+20\d{2}\b", "<DATE>", lowered)
    lowered = re.sub(r"[^a-z0-9<>\s]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def compare_section_texts(
    section_type: str,
    title: str,
    prev_text: str,
    curr_text: str,
    prev_start_page: int,
    prev_end_page: int,
    curr_start_page: int,
    curr_end_page: int,
    prev_quality: float,
    curr_quality: float,
    min_quality: float = 0.45,
) -> SectionDiffResult:
    """Compare two matched sections across years, respecting extraction quality boundaries."""
    prev_pages = f"p.{prev_start_page}" if prev_start_page == prev_end_page else f"pp.{prev_start_page}-{prev_end_page}"
    curr_pages = f"p.{curr_start_page}" if curr_start_page == curr_end_page else f"pp.{curr_start_page}-{curr_end_page}"

    if prev_quality < min_quality or curr_quality < min_quality:
        return SectionDiffResult(
            section_type=section_type,
            title=title,
            previous_pages=prev_pages,
            current_pages=curr_pages,
            similarity_ratio=0.0,
            extraction_reliable=False,
            note=(
                f"Diff suppressed due to low extraction quality "
                f"(prev={prev_quality:.2f}, curr={curr_quality:.2f})."
            ),
        )

    prev_items = extract_sentences_with_pages(prev_text, prev_start_page)
    curr_items = extract_sentences_with_pages(curr_text, curr_start_page)

    prev_norms = [_normalize_for_match(s.text) for s in prev_items]
    curr_norms = [_normalize_for_match(s.text) for s in curr_items]

    prev_set = set(prev_norms)
    curr_set = set(curr_norms)

    added = [item for item, norm in zip(curr_items, curr_norms) if norm not in prev_set]
    removed = [item for item, norm in zip(prev_items, prev_norms) if norm not in curr_set]

    # Filter out trivial near-identical sentences (e.g. minor number tweaks)
    def _is_truly_novel(candidate_norm: str, baseline_norms: list[str]) -> bool:
        for base in baseline_norms[:250]:
            if difflib.SequenceMatcher(None, candidate_norm, base).ratio() >= 0.88:
                return False
        return True

    novel_added = [item for item in added if _is_truly_novel(_normalize_for_match(item.text), prev_norms)]
    novel_removed = [item for item in removed if _is_truly_novel(_normalize_for_match(item.text), curr_norms)]

    ratio = difflib.SequenceMatcher(
        None,
        " ".join(prev_norms[:150]),
        " ".join(curr_norms[:150]),
    ).ratio()

    return SectionDiffResult(
        section_type=section_type,
        title=title,
        previous_pages=prev_pages,
        current_pages=curr_pages,
        similarity_ratio=round(ratio, 3),
        added_sentences=novel_added[:40],
        removed_sentences=novel_removed[:40],
        extraction_reliable=True,
    )
