"""Cross-year section matching and semantic/structural forensic text comparator."""

from dataclasses import dataclass, field
import re
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity


SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(])|\n+")
PAGE_MARKER_RE = re.compile(r"^\[Page\s+(\d+)\]$")

BOILERPLATE_HEADER_RE = re.compile(
    r"^(?:annual\s+report\s+(?:20\d{2}[-–/]?\d{2,4})?|page\s+\d+\s+of\s+\d+|\d{1,3}\s*\|\s*[A-Za-z0-9 &.,-]+|"
    r"corporate\s+identity\s+number.*|cin\s*:\s*[LU]\d{5}.*|registered\s+office\s*:.*)$",
    re.I,
)
STRONG_RISK_TERMS_RE = re.compile(
    r"\b(?:material\s+uncertainty|going\s+concern|default(?:ed)?|unable\s+to\s+(?:repay|meet|service|obtain)|"
    r"adverse\s+opinion|qualified\s+opinion|disclaimer|insolvency|cirp|nclt|sebi\s+investigation|"
    r"material\s+weakness|forensic\s+audit|overdue|breach(?:ed)?\s+covenant|liquidity\s+(?:crunch|stress))\b",
    re.I,
)
SOFTENING_TERMS_RE = re.compile(
    r"\b(?:monitoring|evaluating|may\s+(?:affect|impact)|expected\s+to\s+stabili[sz]e|"
    r"contingent\s+upon|under\s+discussion|manageable|no\s+material\s+impact\s+expected|resolved)\b",
    re.I,
)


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
    strengthened_disclosures: list[dict] = field(default_factory=list)
    weakened_disclosures: list[dict] = field(default_factory=list)
    extraction_reliable: bool = True
    note: str = ""


def extract_sentences_with_pages(section_text: str, default_page: int = 1) -> list[SentenceItem]:
    """Split `[Page N]`-annotated section text into clean sentences with page numbers, ignoring running headers/footers."""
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
        if BOILERPLATE_HEADER_RE.match(line):
            continue
        for sent in SENTENCE_SPLIT_RE.split(line):
            cleaned = re.sub(r"\s+", " ", sent).strip()
            if len(cleaned) >= 20 and not BOILERPLATE_HEADER_RE.match(cleaned):
                items.append(SentenceItem(text=cleaned, page_number=current_page))
    return items


def _normalize_for_match(text: str) -> str:
    """Normalize dates, FY tags, page numbers, and minor formatting for robust semantic matching."""
    lowered = text.lower()
    lowered = re.sub(r"\b(?:fy\s*)?20\d{2}\s*[-–/]\s*\d{2,4}\b", "<FY>", lowered)
    lowered = re.sub(r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+20\d{2}\b", "<DATE>", lowered)
    lowered = re.sub(r"\b(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+20\d{2}\b", "<DATE>", lowered)
    lowered = re.sub(r"\b\d{2}[./-]\d{2}[./-]20\d{2}\b", "<DATE>", lowered)
    lowered = re.sub(r"\b(?:note\s+(?:no\.?\s*)?\d+|page\s+\d+)\b", "<REF>", lowered)
    lowered = re.sub(r"[^a-z0-9<>\s]", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def _filter_novel_sentences(
    candidates: list[tuple[SentenceItem, str]],
    baseline_norms: list[str],
    max_results: int = 40,
) -> list[SentenceItem]:
    """Select genuinely novel sentences using exact match, token-Jaccard, and TF-IDF semantic cosine filtering."""
    if not candidates:
        return []
    base_clean = [b for b in baseline_norms[:600] if len(b.split()) >= 3]
    baseline_sets = [set(b.split()) for b in base_clean]

    # Compute batch TF-IDF cosine similarities against baseline sentences to filter minor rewordings
    cos_max: list[float] = [0.0] * len(candidates)
    if base_clean:
        try:
            cand_norms = [c[1] for c in candidates]
            vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, stop_words="english")
            mat = vec.fit_transform(base_clean + cand_norms)
            base_mat = mat[: len(base_clean)]
            cand_mat = mat[len(base_clean) :]
            sims = cosine_similarity(cand_mat, base_mat)
            cos_max = [float(row.max()) if row.size else 0.0 for row in sims]
        except Exception:
            cos_max = [0.0] * len(candidates)

    results: list[SentenceItem] = []
    for idx, (item, norm) in enumerate(candidates):
        tokens = set(norm.split())
        if len(tokens) < 3:
            continue
        if cos_max[idx] >= 0.80:
            continue
        is_dup = False
        for b_set in baseline_sets:
            if not b_set:
                continue
            inter = len(tokens & b_set)
            union = len(tokens) + len(b_set) - inter
            if union > 0 and (inter / union) >= 0.78:
                is_dup = True
                break
        if not is_dup:
            results.append(item)
            if len(results) >= max_results:
                break
    return results


_TOPIC_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("debt_covenants", re.compile(r"\b(?:loan|borrowings?|covenant|repayment|debt|credit\s+facilit(?:y|ies)|ncd|debenture)\b", re.I)),
    ("liquidity_gc", re.compile(r"\b(?:liquidity|cash\s+flow|working\s+capital|going\s+concern|short[- ]term\s+repay)\b", re.I)),
    ("litigation_reg", re.compile(r"\b(?:tax|sebi|nclt|investigation|litigation|penalty|tribunal|arbitration)\b", re.I)),
    ("controls_audit", re.compile(r"\b(?:internal\s+control|weakness|audit|compliance)\b", re.I)),
]


def _topics_of(text: str) -> set[str]:
    return {t_name for t_name, pat in _TOPIC_PATTERNS if pat.search(text)}


def _detect_disclosure_direction_shifts(
    prev_items: list[SentenceItem],
    curr_items: list[SentenceItem],
    prev_norms: list[str],
    curr_norms: list[str],
) -> tuple[list[dict], list[dict]]:
    """Pair overlapping risk disclosures across years (by cosine OR shared risk topic) and classify strengthened vs weakened shifts."""
    if not prev_items or not curr_items:
        return [], []
    strengthened: list[dict] = []
    weakened: list[dict] = []

    p_clean = [(i, item, norm, _topics_of(item.text)) for i, (item, norm) in enumerate(zip(prev_items[:250], prev_norms[:250])) if len(norm.split()) >= 5]
    c_clean = [(i, item, norm, _topics_of(item.text)) for i, (item, norm) in enumerate(zip(curr_items[:250], curr_norms[:250])) if len(norm.split()) >= 5]
    if not p_clean or not c_clean:
        return [], []

    try:
        vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, stop_words="english")
        mat = vec.fit_transform([x[2] for x in p_clean] + [x[2] for x in c_clean])
        sim_mat = cosine_similarity(mat[len(p_clean) :], mat[: len(p_clean)])
    except Exception:
        return [], []

    for c_idx, (_, c_item, c_norm, c_topics) in enumerate(c_clean):
        row = sim_mat[c_idx]
        if not row.size:
            continue

        # Find best prior match weighted by semantic similarity + shared financial risk topic
        best_p_pos = -1
        best_eff = -1.0
        best_sim = 0.0
        for p_pos, (_, _, _, p_topics) in enumerate(p_clean):
            raw_sim = float(row[p_pos])
            shared = len(c_topics & p_topics)
            eff = raw_sim + (0.25 * shared)
            if eff > best_eff:
                best_eff = eff
                best_p_pos = p_pos
                best_sim = raw_sim

        if best_p_pos < 0:
            continue
        _, p_item, p_norm, p_topics = p_clean[best_p_pos]
        if c_norm == p_norm:
            continue
        shared_topic = bool(c_topics & p_topics)
        if not ((0.28 <= best_sim < 0.92) or (shared_topic and best_sim < 0.92)):
            continue

        prev_strong = len(STRONG_RISK_TERMS_RE.findall(p_item.text))
        curr_strong = len(STRONG_RISK_TERMS_RE.findall(c_item.text))
        prev_soft = len(SOFTENING_TERMS_RE.findall(p_item.text))
        curr_soft = len(SOFTENING_TERMS_RE.findall(c_item.text))

        if curr_strong > prev_strong or (prev_soft > 0 and curr_strong >= 1 and curr_soft == 0):
            strengthened.append(
                {
                    "previous_page": p_item.page_number,
                    "current_page": c_item.page_number,
                    "previous_text": p_item.text[:260],
                    "current_text": c_item.text[:260],
                    "similarity": round(best_sim, 3),
                }
            )
        elif (prev_strong > curr_strong and curr_strong == 0) or (curr_soft > prev_soft and (prev_strong >= 1 or prev_soft >= 1)):
            weakened.append(
                {
                    "previous_page": p_item.page_number,
                    "current_page": c_item.page_number,
                    "previous_text": p_item.text[:260],
                    "current_text": c_item.text[:260],
                    "similarity": round(best_sim, 3),
                }
            )

    return strengthened[:15], weakened[:15]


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

    added_candidates = [(item, norm) for item, norm in zip(curr_items, curr_norms) if norm not in prev_set]
    removed_candidates = [(item, norm) for item, norm in zip(prev_items, prev_norms) if norm not in curr_set]

    novel_added = _filter_novel_sentences(added_candidates, prev_norms, max_results=40)
    novel_removed = _filter_novel_sentences(removed_candidates, curr_norms, max_results=40)
    strengthened, weakened = _detect_disclosure_direction_shifts(prev_items, curr_items, prev_norms, curr_norms)

    # Fast token-bag overlap similarity for section-level similarity metric
    prev_vocab = set(" ".join(prev_norms[:300]).split())
    curr_vocab = set(" ".join(curr_norms[:300]).split())
    union_len = len(prev_vocab | curr_vocab)
    ratio = (len(prev_vocab & curr_vocab) / union_len) if union_len else 0.0

    return SectionDiffResult(
        section_type=section_type,
        title=title,
        previous_pages=prev_pages,
        current_pages=curr_pages,
        similarity_ratio=round(ratio, 3),
        added_sentences=novel_added,
        removed_sentences=novel_removed,
        strengthened_disclosures=strengthened,
        weakened_disclosures=weakened,
        extraction_reliable=True,
    )
