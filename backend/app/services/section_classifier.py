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
            re.compile(r"\bsignificant\s+accounting\s+policies\b", re.I),
            re.compile(r"\bmaterial\s+accounting\s+policies\b", re.I),
            re.compile(r"\bbasis\s+of\s+preparation\s+and\s+(?:significant\s+)?accounting\s+policies\b", re.I),
        ],
    ),
    (
        "related_party_transactions",
        "Related Party Transactions",
        [
            re.compile(r"\brelated\s+party\s+(?:transactions|disclosures)\b", re.I),
            re.compile(r"\bnote\s+\d+\s*[:.\-]?\s*related\s+part(?:y|ies)\b", re.I),
        ],
    ),
    (
        "contingent_liabilities",
        "Contingent Liabilities and Commitments",
        [
            re.compile(r"\bcontingent\s+liabilities\s*(?:and\s+commitments)?\b", re.I),
        ],
    ),
    (
        "notes_to_accounts",
        "Notes to Financial Statements",
        [
            re.compile(r"\bnotes\s+(?:forming\s+part\s+of|to)\s+(?:the\s+)?(?:consolidated\s+|standalone\s+)?financial\s+statements\b", re.I),
        ],
    ),
]

TOC_LINE_RE = re.compile(r"\.{3,}\s*\d+\s*$")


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


def _is_toc_page(text: str) -> bool:
    """Detect Table of Contents pages so dotted-leader entries are not misclassified as sections."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if not lines:
        return False
    first_chunk = " ".join(lines[:5]).lower()
    dotted = sum(1 for ln in lines if TOC_LINE_RE.search(ln))
    if "table of contents" in first_chunk or "contents" in lines[0].lower():
        return dotted >= 2 or len(lines) < 35
    return dotted >= 4


def _match_page_sections(page: PageExtraction) -> list[tuple[str, str]]:
    """Identify statutory section types present on a page (ordered by position in page)."""
    if _is_toc_page(page.text):
        return []

    matches: list[tuple[int, str, str]] = []
    # Check headings in top portion or explicit note headings throughout the page
    for sec_type, label, patterns in SECTION_DEFINITIONS:
        for pat in patterns:
            m = pat.search(page.text)
            if m:
                matches.append((m.start(), sec_type, label))
                break

    matches.sort(key=lambda item: item[0])
    # Deduplicate preserving order
    seen: set[str] = set()
    ordered: list[tuple[str, str]] = []
    for _, sec_type, label in matches:
        if sec_type not in seen:
            seen.add(sec_type)
            ordered.append((sec_type, label))
    return ordered


def classify_sections(pages: list[PageExtraction]) -> list[IdentifiedSection]:
    """Group extracted pages into logical Indian annual report sections.

    Major top-level sections propagate across subsequent pages until the next
    major section header, while embedded note sections (like Related Party
    Transactions or Contingent Liabilities) are also captured cleanly on the
    pages where they appear.
    """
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

    for page in pages:
        matched = _match_page_sections(page)
        matched_majors = [(t, lbl) for t, lbl in matched if t in major_types]
        matched_embedded = [(t, lbl) for t, lbl in matched if t in embedded_types]

        if matched_majors:
            # First major heading sets/updates active major section
            active_major, lbl = matched_majors[0]
            titles.setdefault(active_major, lbl)
            for t, l in matched_majors:
                titles.setdefault(t, l)
                buckets.setdefault(t, [])
                if page not in buckets[t]:
                    buckets[t].append(page)
        elif active_major:
            buckets.setdefault(active_major, [])
            if page not in buckets[active_major]:
                buckets[active_major].append(page)

        for emb_t, emb_lbl in matched_embedded:
            titles.setdefault(emb_t, emb_lbl)
            buckets.setdefault(emb_t, [])
            if page not in buckets[emb_t]:
                buckets[emb_t].append(page)

    # Fallback if no statutory headings were recognized (e.g., short or non-standard PDF)
    if not buckets:
        all_text = "\n\n".join(f"[Page {p.page_number}]\n{p.text}" for p in pages)
        avg_q = round(sum(p.extraction_quality for p in pages) / len(pages), 3)
        all_tables = [t for p in pages for t in p.tables]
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
            )
        ]

    sections: list[IdentifiedSection] = []
    for sec_type, sec_pages in buckets.items():
        sec_pages_sorted = sorted(sec_pages, key=lambda p: p.page_number)
        combined_text = "\n\n".join(f"[Page {p.page_number}]\n{p.text}" for p in sec_pages_sorted)
        avg_q = round(sum(p.extraction_quality for p in sec_pages_sorted) / len(sec_pages_sorted), 3)
        tables = [tbl for p in sec_pages_sorted for tbl in p.tables]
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
            )
        )

    sections.sort(key=lambda s: s.start_page)
    return sections
