"""Indian Annual Report section identification and cross-year alignment."""

from dataclasses import dataclass, field
import re

from app.services.pdf_extractor import PageExtraction


SECTION_DEFINITIONS: list[tuple[str, str, list[re.Pattern[str]]]] = [
    (
        "independent_auditors_report",
        "Independent Auditor's Report",
        [
            re.compile(r"\bindependent\s+auditor['’]?s['’]?\s+report\b", re.I),
            re.compile(r"\breport\s+on\s+the\s+(?:standalone|consolidated)\s+financial\s+statements\b", re.I),
        ],
    ),
    (
        "key_audit_matters",
        "Key Audit Matters",
        [
            re.compile(r"\bkey\s+audit\s+matters?\b", re.I),
        ],
    ),
    (
        "md_and_a",
        "Management Discussion and Analysis",
        [
            re.compile(r"\bmanagement\s+discussion\s+and\s+analysis\b", re.I),
            re.compile(r"\bmanagement['’]?s\s+discussion\s*&\s*analysis\b", re.I),
        ],
    ),
    (
        "corporate_governance",
        "Corporate Governance",
        [
            re.compile(r"\breport\s+on\s+corporate\s+governance\b", re.I),
            re.compile(r"\bcorporate\s+governance\s+report\b", re.I),
        ],
    ),
    (
        "balance_sheet",
        "Balance Sheet",
        [
            re.compile(r"\b(?:consolidated\s+|standalone\s+)?balance\s+sheet\s+as\s+at\b", re.I),
            re.compile(r"^\s*(?:consolidated\s+|standalone\s+)?balance\s+sheet\s*$", re.I | re.M),
        ],
    ),
    (
        "profit_and_loss",
        "Profit and Loss Statement",
        [
            re.compile(r"\bstatement\s+of\s+profit\s+and\s+loss\b", re.I),
            re.compile(r"\bprofit\s+and\s+loss\s+account\b", re.I),
        ],
    ),
    (
        "cash_flow",
        "Cash Flow Statement",
        [
            re.compile(r"\b(?:consolidated\s+|standalone\s+)?cash\s+flow\s+statement\b", re.I),
            re.compile(r"\bstatement\s+of\s+cash\s+flows\b", re.I),
        ],
    ),
    (
        "accounting_policies",
        "Significant Accounting Policies",
        [
            re.compile(r"\bsignificant\s+accounting\s+polic(?:y|ies)\b", re.I),
            re.compile(r"\bmaterial\s+accounting\s+polic(?:y|ies)\b", re.I),
            re.compile(r"\bbasis\s+of\s+preparation\b", re.I),
            re.compile(r"\bnote\s+[123]\s*[:.\-]?\s*(?:company\s+information|basis\s+of\s+preparation|significant\s+accounting)", re.I),
        ],
    ),
    (
        "related_party_transactions",
        "Related Party Transactions",
        [
            re.compile(r"\bnote\s+\d+\s*[:.\-]?\s*related\s+part(?:y|ies)\b", re.I),
            re.compile(r"\brelated\s+party\s+(?:relationships|transactions|disclosures)\b", re.I),
            re.compile(r"\bind\s+as\s+24\s*[-–:]\s*[\"“]?related\s+party", re.I),
        ],
    ),
    (
        "contingent_liabilities",
        "Contingent Liabilities and Commitments",
        [
            re.compile(r"\bnote\s+\d+\s*[:.\-]?\s*contingent\s+liabilit", re.I),
            re.compile(r"\bcontingent\s+liabilit(?:y|ies)\s*(?:a[mn]o?\s+commitments|and\s+commitments)?\b", re.I),
            re.compile(r"\bind\s+as\s+37\b.*\bcontingent", re.I),
        ],
    ),
    (
        "notes_to_accounts",
        "Notes to Financial Statements",
        [
            re.compile(r"\bnotes\s+(?:forming\s+part\s+of|to)\s+(?:the\s+)?(?:consolidated\s+|standalone\s+)?f[il1]nanc[il1]a[il1]\s+statements\b", re.I),
        ],
    ),
]

TOC_LINE_RE = re.compile(r"\.{3,}\s*\d+\s*$")
STANDALONE_PAGE_NUM_RE = re.compile(r"^\d{1,3}$")


@dataclass
class IdentifiedSection:
    """Normalized annual report section spanning one or more pages."""

    section_type: str
    title: str
    start_page: int
    end_page: int
    extraction_quality: float
    word_count: int
    text_content: str
    tables_json: list = field(default_factory=list)
    page_texts: dict[int, str] = field(default_factory=dict)
    page_types: dict[int, str] = field(default_factory=dict)
    extraction_status: str = "ok"


NEW_NOTE_HEADING_RE = re.compile(r"^\s*note\s+\d+\s*[:.\-]", re.I | re.M)
AUDITOR_CONTEXT_RE = re.compile(
    r"\bindependent\s+auditor['’]?s['’]?\s+report\b|\bannexure[-\s]?[ab]\s+to\s+the\s+independent\s+auditor",
    re.I,
)


def _is_toc_page(text: str) -> bool:
    """Detect Table of Contents pages (dotted leaders or alternating heading/page-number lines)."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return False
    first_chunk = " ".join(lines[:6]).lower()
    dotted = sum(1 for ln in lines if TOC_LINE_RE.search(ln))
    standalone_nums = sum(1 for ln in lines if STANDALONE_PAGE_NUM_RE.match(ln))
    has_toc_header = "table of contents" in first_chunk or any(ln.lower() == "contents" for ln in lines[:4])
    if has_toc_header:
        return dotted >= 2 or standalone_nums >= 4 or len(lines) < 40
    return dotted >= 4 or (standalone_nums >= 8 and standalone_nums / max(len(lines), 1) >= 0.25)


def _match_page_sections(page: PageExtraction) -> list[tuple[str, str]]:
    """Identify statutory section types present on a page without false triggers from prose mentions."""
    if _is_toc_page(page.text):
        return []

    top_chunk = page.text[:550]
    is_auditor_page = bool(AUDITOR_CONTEXT_RE.search(top_chunk))
    is_gov_page = bool(re.search(r"\b(?:corporate\s+governance|audit\s+committee\s+met|whistle\s+blower)\b", top_chunk, re.I))

    matches: list[tuple[int, str, str]] = []
    for sec_type, label, patterns in SECTION_DEFINITIONS:
        if is_auditor_page and sec_type not in {"independent_auditors_report", "key_audit_matters"}:
            continue
        for pat in patterns:
            m = pat.search(page.text)
            if m:
                pos = m.start()
                # Primary statements and Notes header must appear as section headers (top of page or own heading line),
                # never inside a 1-line Balance Sheet footnote ("Significant accounting policies 1-3")
                if sec_type in {"balance_sheet", "profit_and_loss", "cash_flow"}:
                    if pos > 380 and not re.search(rf"^\s*{pat.pattern}\b", page.text, re.I | re.M):
                        continue
                if sec_type == "accounting_policies":
                    snippet_after = page.text[m.start() : m.end() + 25].lower()
                    if re.search(r"1\s*[-–to]+\s*[2345]\b", snippet_after):
                        continue
                    if pos > 650 and "note" not in m.group(0).lower():
                        continue
                if sec_type in {"related_party_transactions", "contingent_liabilities"} and is_gov_page:
                    # Skip 1-line Governance boilerplate if page isn't an Ind AS Note page
                    if "note" not in m.group(0).lower() and "ind as" not in page.text.lower():
                        continue
                matches.append((pos, sec_type, label))
                break

    matches.sort(key=lambda item: item[0])
    seen: set[str] = set()
    ordered: list[tuple[str, str]] = []
    for _, sec_type, label in matches:
        if sec_type not in seen:
            seen.add(sec_type)
            ordered.append((sec_type, label))
    return ordered


def classify_sections(pages: list[PageExtraction]) -> list[IdentifiedSection]:
    """Group extracted pages into logical Indian annual report sections with multi-page note continuity."""
    if not pages:
        return []

    major_types = {
        "independent_auditors_report",
        "md_and_a",
        "corporate_governance",
        "balance_sheet",
        "profit_and_loss",
        "cash_flow",
        "accounting_policies",
        "notes_to_accounts",
    }
    embedded_types = {
        "key_audit_matters",
        "related_party_transactions",
        "contingent_liabilities",
    }

    buckets: dict[str, list[PageExtraction]] = {}
    titles: dict[str, str] = {}
    active_major: str | None = None
    active_embedded_note: str | None = None

    for page in pages:
        matched = _match_page_sections(page)
        matched_majors = [(t, lbl) for t, lbl in matched if t in major_types]
        matched_embedded = [(t, lbl) for t, lbl in matched if t in embedded_types]

        if matched_majors:
            active_major, lbl = matched_majors[0]
            titles.setdefault(active_major, lbl)
            for t, l in matched_majors:
                titles.setdefault(t, l)
                buckets.setdefault(t, [])
                if page not in buckets[t]:
                    buckets[t].append(page)
            # Leaving Notes/switching to Balance Sheet / Auditor ends any previous embedded note span
            if active_major != "notes_to_accounts":
                active_embedded_note = None
        elif active_major:
            # Primary financial statements (BS, P&L, CF) are compact 1-3 page statements; avoid swallowing later Notes
            if active_major in {"balance_sheet", "profit_and_loss", "cash_flow"} and NEW_NOTE_HEADING_RE.search(page.text[:450]):
                active_major = "notes_to_accounts"
                titles.setdefault("notes_to_accounts", "Notes to Financial Statements")
            buckets.setdefault(active_major, [])
            if page not in buckets[active_major]:
                buckets[active_major].append(page)

        # Track multi-page embedded note spans (e.g., Note 45 Contingent Liabilities pp.86-87, Note 47 RPT pp.89-92)
        if matched_embedded:
            for emb_t, emb_lbl in matched_embedded:
                titles.setdefault(emb_t, emb_lbl)
                buckets.setdefault(emb_t, [])
                if page not in buckets[emb_t]:
                    buckets[emb_t].append(page)
            note_emb = [t for t, _ in matched_embedded if t in {"related_party_transactions", "contingent_liabilities"}]
            if note_emb:
                active_embedded_note = note_emb[-1]
        elif active_embedded_note:
            # Continue appending scanned continuation pages until a new numbered Note or major section begins
            starts_new_note = bool(NEW_NOTE_HEADING_RE.search(page.text[:450]))
            if starts_new_note or matched_majors:
                active_embedded_note = None
            else:
                buckets.setdefault(active_embedded_note, [])
                if page not in buckets[active_embedded_note]:
                    buckets[active_embedded_note].append(page)

    if not buckets:
        all_text = "\n\n".join(f"[Page {p.page_number}]\n{p.text}" for p in pages)
        avg_q = round(sum(p.extraction_quality for p in pages) / len(pages), 3)
        all_tables = [t for p in pages for t in p.tables]
        st = "unreadable_scan" if avg_q < 0.45 else ("ocr_reconstructed" if any(p.ocr_applied for p in pages) else "ok")
        return [
            IdentifiedSection(
                section_type="notes_to_accounts",
                title="Unclassified Document Body",
                start_page=pages[0].page_number,
                end_page=pages[-1].page_number,
                extraction_quality=avg_q,
                word_count=len(all_text.split()),
                text_content=all_text,
                tables_json=all_tables,
                page_texts={p.page_number: p.text for p in pages},
                page_types={p.page_number: getattr(p, "page_type", "native_text") for p in pages},
                extraction_status=st,
            )
        ]

    sections: list[IdentifiedSection] = []
    for sec_type, sec_pages in buckets.items():
        sec_pages_sorted = sorted(sec_pages, key=lambda p: p.page_number)
        combined_text = "\n\n".join(f"[Page {p.page_number}]\n{p.text}" for p in sec_pages_sorted)
        avg_q = round(sum(p.extraction_quality for p in sec_pages_sorted) / len(sec_pages_sorted), 3)
        tables = [tbl for p in sec_pages_sorted for tbl in p.tables]
        st = "unreadable_scan" if avg_q < 0.45 else ("ocr_reconstructed" if any(p.ocr_applied for p in sec_pages_sorted) else "ok")
        sections.append(
            IdentifiedSection(
                section_type=sec_type,
                title=titles[sec_type],
                start_page=sec_pages_sorted[0].page_number,
                end_page=sec_pages_sorted[-1].page_number,
                extraction_quality=avg_q,
                word_count=len(combined_text.split()),
                text_content=combined_text,
                tables_json=tables,
                page_texts={p.page_number: p.text for p in sec_pages_sorted},
                page_types={p.page_number: getattr(p, "page_type", "native_text") for p in sec_pages_sorted},
                extraction_status=st,
            )
        )

    sections.sort(key=lambda s: s.start_page)
    return sections
