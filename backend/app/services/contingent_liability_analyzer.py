"""Module D: Contingent Liability and off-balance-sheet commitment analyzer (Ind AS 37 / AS 29)."""

from dataclasses import dataclass, field
import re

from app.services.section_classifier import IdentifiedSection
from app.services.text_comparator import extract_sentences_with_pages


@dataclass
class ContingentSignal:
    """Structured warning from Contingent Liabilities comparison."""

    title: str
    severity: str
    previous_observation: str
    current_observation: str
    evidence_snippet: str
    page_number: int | None
    previous_page_number: int | None
    change_explanation: str
    score_contribution: float
    score_reason: str
    confidence_level: str
    alternative_explanations: list[str] = field(default_factory=list)


CONTINGENT_CATEGORIES: list[tuple[str, str, re.Pattern[str], float]] = [
    (
        "total_contingent",
        "Total Contingent Liabilities",
        re.compile(r"\btotal\s+contingent\s+liabilities\b", re.I),
        28.0,
    ),
    (
        "tax_disputes",
        "Income Tax / GST / Excise / Customs Disputes",
        re.compile(r"\b(?:income\s+tax|gst|service\s+tax|excise|customs|sales\s+tax|tax\s+demand|show\s+cause\s+notice)\b", re.I),
        22.0,
    ),
    (
        "legal_claims",
        "Legal Proceedings, Arbitrations & Claims Against Company",
        re.compile(r"\b(?:claims?\s+against\s+the\s+company|legal\s+proceedings?|arbitration|litigation|disputed\s+dues)\b", re.I),
        24.0,
    ),
    (
        "guarantees",
        "Bank & Corporate Guarantees / Letters of Credit",
        re.compile(r"\b(?:guarantees?\s+(?:given|outstanding|issued)|bank\s+guarantees?|letters?\s+of\s+credit)\b", re.I),
        24.0,
    ),
]

NUM_RE = re.compile(r"(?:₹|rs\.?|inr)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)", re.I)
ESCALATION_RE = re.compile(
    r"\b(?:probable|adverse\s+order|attachment|freezing|enforcement\s+directorate|penalty|sebi|rbi\s+directive|invocation\s+of\s+guarantee|unascertainable)\b",
    re.I,
)


def _extract_contingent_metric(section: IdentifiedSection | None, pat: re.Pattern[str]) -> tuple[float | None, int | None, str | None, bool]:
    if not section:
        return None, None, None, False
    best_amt: float | None = None
    best_page: int | None = None
    best_sent: str | None = None
    escalated = False

    for item in extract_sentences_with_pages(section.text_content, section.start_page):
        if pat.search(item.text):
            if ESCALATION_RE.search(item.text):
                escalated = True
            sanitized_for_nums = re.sub(
                r"\b(?:note\s+(?:no\.?\s*)?\d+|ind\s+as\s+\d+|\d{1,2}\s+(?:jan|feb|mar|march|apr|april|may|jun|june|jul|july|aug|sep|oct|nov|dec)\w*\s*\d{2,4})\b",
                " ",
                item.text,
                flags=re.I,
            )
            for m in NUM_RE.finditer(sanitized_for_nums):
                raw = m.group(1).replace(",", "")
                try:
                    val = float(raw)
                except ValueError:
                    continue
                if 1990 <= val <= 2035 and "." not in m.group(1):
                    continue
                if val > 0 and (best_amt is None or val > best_amt):
                    best_amt = val
                    best_page = item.page_number
                    best_sent = item.text
            if best_sent is None:
                best_page = item.page_number
                best_sent = item.text

    for table in section.tables_json:
        for row in table:
            row_str = " ".join(c for c in row if c)
            if pat.search(row_str):
                if ESCALATION_RE.search(row_str):
                    escalated = True
                for cell in row:
                    cleaned = cell.replace(",", "").strip()
                    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
                        val = float(cleaned)
                        if not (1990 <= val <= 2035 and "." not in cleaned) and val > 0:
                            if best_amt is None or val > best_amt:
                                best_amt = val
                                best_sent = best_sent or row_str
                                best_page = best_page or section.start_page

    return best_amt, best_page, best_sent, escalated


def analyze_contingent_liabilities(
    prev_sections: dict[str, IdentifiedSection],
    curr_sections: dict[str, IdentifiedSection],
) -> tuple[float, list[ContingentSignal]]:
    """Compare Ind AS 37 / AS 29 contingent liabilities and disclosure language shifts."""
    prev_cl = prev_sections.get("contingent_liabilities") or prev_sections.get("notes_to_accounts")
    curr_cl = curr_sections.get("contingent_liabilities") or curr_sections.get("notes_to_accounts")

    if not curr_cl:
        return 0.0, []

    signals: list[ContingentSignal] = []
    raw_score = 0.0

    for _key, label, pat, weight in CONTINGENT_CATEGORIES:
        prev_amt, prev_page, prev_sent, prev_esc = _extract_contingent_metric(prev_cl, pat)
        curr_amt, curr_page, curr_sent, curr_esc = _extract_contingent_metric(curr_cl, pat)

        if curr_sent is None:
            continue

        if prev_amt and curr_amt and prev_amt > 0:
            pct = ((curr_amt - prev_amt) / prev_amt) * 100.0
            if pct >= 40.0 or (pct >= 20.0 and curr_esc):
                sev = "high" if (pct >= 80.0 or curr_esc) else "moderate"
                contrib = weight if sev == "high" else round(weight * 0.65, 2)
                raw_score += contrib
                signals.append(
                    ContingentSignal(
                        title=f"Expansion in {label}",
                        severity=sev,
                        previous_observation=f"Prior value ~{prev_amt:,.2f} ({prev_sent[:170] if prev_sent else ''})",
                        current_observation=f"Current value ~{curr_amt:,.2f} (+{pct:.1f}%): {curr_sent[:170]}",
                        evidence_snippet=curr_sent[:380],
                        page_number=curr_page,
                        previous_page_number=prev_page,
                        change_explanation=f"{label} increased by {pct:.1f}% year-over-year.",
                        score_contribution=contrib,
                        score_reason=f"Contingent exposure increased +{pct:.1f}% relative to prior year.",
                        confidence_level="high" if curr_esc else "medium",
                        alternative_explanations=[
                            "Routine industry-wide indirect tax/transfer-pricing assessments currently under appellate stay.",
                            "Performance bank guarantees issued for newly won long-term infrastructure/EPC contracts.",
                        ],
                    )
                )
        elif curr_esc and not prev_esc:
            contrib = round(weight * 0.8, 2)
            raw_score += contrib
            signals.append(
                ContingentSignal(
                    title=f"Escalated Risk Language in {label}",
                    severity="high",
                    previous_observation=prev_sent[:220] if prev_sent else "No adverse/unascertainable risk qualifiers detected.",
                    current_observation=curr_sent[:240],
                    evidence_snippet=curr_sent[:380],
                    page_number=curr_page,
                    previous_page_number=prev_page,
                    change_explanation="Disclosure introduces escalated legal/regulatory risk wording (e.g., guarantee invocation, penalty, or unascertainable liability).",
                    score_contribution=contrib,
                    score_reason="Qualitative escalation in off-balance-sheet contingency disclosure.",
                    confidence_level="medium",
                    alternative_explanations=[
                        "Conservative legal counsel update pending appellate hearing without cash outflow certainty.",
                    ],
                )
            )

    return round(min(100.0, raw_score), 2), signals
