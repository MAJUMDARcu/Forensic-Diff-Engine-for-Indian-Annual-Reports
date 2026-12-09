"""Module B: Related Party Transaction (Ind AS 24 / AS 18) forensic analyzer."""

from dataclasses import dataclass, field
import re

from app.services.section_classifier import IdentifiedSection
from app.services.text_comparator import extract_sentences_with_pages


@dataclass
class RPTSignal:
    """Structured warning signal from Related Party disclosure comparison."""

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


AMOUNT_RE = re.compile(r"(?:₹|rs\.?|inr)?\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:crore|cr|lakh|lakhs|million)?", re.I)

RPT_CATEGORIES: list[tuple[str, str, re.Pattern[str], float]] = [
    (
        "loans_advances",
        "Loans & Advances to Related Parties / Subsidiaries",
        re.compile(r"\b(?:loans?\s+(?:and\s+)?advances?\s+(?:given|granted|to)|inter[- ]corporate\s+deposits?)\b", re.I),
        28.0,
    ),
    (
        "guarantees",
        "Corporate Guarantees / Collateral on Behalf of Related Parties",
        re.compile(r"\b(?:corporate\s+guarantees?|guarantees?\s+(?:given|issued|outstanding)|letter\s+of\s+comfort)\b", re.I),
        24.0,
    ),
    (
        "promoter_director",
        "Transactions with Promoters, Directors, or Group Entities",
        re.compile(r"\b(?:promoter|key\s+management\s+personnel|kmp|entities\s+controlled\s+by\s+directors|associate\s+companies)\b", re.I),
        20.0,
    ),
    (
        "outstanding_balances",
        "Year-End Outstanding Receivables / Balances Due from Related Parties",
        re.compile(r"\b(?:balances?\s+outstanding|amount\s+receivable\s+from|dues\s+from\s+related\s+parties)\b", re.I),
        22.0,
    ),
    (
        "total_rpt",
        "Total Related-Party Transaction Volume",
        re.compile(r"\btotal\s+related\s+party\s+transactions\b", re.I),
        25.0,
    ),
]

RISK_MODIFIERS_RE = re.compile(
    r"\b(?:unsecured|interest[- ]free|written\s+off|doubtful|impairment|overdue|default|without\s+repayment\s+terms)\b",
    re.I,
)


def _extract_category_amounts(section: IdentifiedSection | None, pattern: re.Pattern[str]) -> tuple[float | None, int | None, str | None, bool]:
    """Extract max monetary figure, page, sentence, and risk modifier flag for an RPT category."""
    if not section:
        return None, None, None, False
    best_amt: float | None = None
    best_page: int | None = None
    best_sent: str | None = None
    has_risk_modifier = False

    for item in extract_sentences_with_pages(section.text_content, section.start_page):
        if pattern.search(item.text):
            if RISK_MODIFIERS_RE.search(item.text):
                has_risk_modifier = True
            nums = []
            for m in AMOUNT_RE.finditer(item.text):
                raw_num = m.group(1).replace(",", "")
                try:
                    val = float(raw_num)
                except ValueError:
                    continue
                # Filter out likely year numbers like 2018, 2019, 2020 unless clearly larger/decimal
                if 1990 <= val <= 2035 and "." not in m.group(1):
                    continue
                if val > 0:
                    nums.append(val)
            if nums:
                candidate = max(nums)
                if best_amt is None or candidate > best_amt:
                    best_amt = candidate
                    best_page = item.page_number
                    best_sent = item.text
            elif best_sent is None:
                best_page = item.page_number
                best_sent = item.text

    # Also check structured tables extracted from this section
    for table in section.tables_json:
        for row in table:
            row_str = " ".join(cell for cell in row if cell)
            if pattern.search(row_str):
                if RISK_MODIFIERS_RE.search(row_str):
                    has_risk_modifier = True
                for cell in row:
                    cleaned = cell.replace(",", "").strip()
                    if re.fullmatch(r"\d+(?:\.\d+)?", cleaned):
                        val = float(cleaned)
                        if not (1990 <= val <= 2035 and "." not in cleaned) and val > 0:
                            if best_amt is None or val > best_amt:
                                best_amt = val
                                best_sent = best_sent or row_str
                                best_page = best_page or section.start_page

    return best_amt, best_page, best_sent, has_risk_modifier


def analyze_related_party_transactions(
    prev_sections: dict[str, IdentifiedSection],
    curr_sections: dict[str, IdentifiedSection],
) -> tuple[float, list[RPTSignal]]:
    """Analyze Ind AS 24 / AS 18 related-party disclosures across consecutive years."""
    prev_rpt = prev_sections.get("related_party_transactions") or prev_sections.get("notes_to_accounts")
    curr_rpt = curr_sections.get("related_party_transactions") or curr_sections.get("notes_to_accounts")

    if not curr_rpt:
        return 0.0, []

    signals: list[RPTSignal] = []
    raw_score = 0.0

    for _key, label, pat, weight in RPT_CATEGORIES:
        prev_amt, prev_page, prev_sent, prev_mod = _extract_category_amounts(prev_rpt, pat)
        curr_amt, curr_page, curr_sent, curr_mod = _extract_category_amounts(curr_rpt, pat)

        if curr_sent is None:
            continue

        # Quantitative jump check (only flag large or newly introduced unsecured/risky exposures)
        if prev_amt and curr_amt and prev_amt > 0:
            pct_increase = ((curr_amt - prev_amt) / prev_amt) * 100.0
            if pct_increase >= 50.0 or (pct_increase >= 25.0 and curr_mod):
                severity = "high" if (pct_increase >= 100.0 or curr_mod) else "moderate"
                contrib = weight if severity == "high" else round(weight * 0.65, 2)
                raw_score += contrib
                signals.append(
                    RPTSignal(
                        title=f"Significant Increase in {label}",
                        severity=severity,
                        previous_observation=f"Prior value ~{prev_amt:,.2f} ({prev_sent[:180] if prev_sent else 'recorded'})",
                        current_observation=f"Current value ~{curr_amt:,.2f} (+{pct_increase:.1f}%): {curr_sent[:180]}",
                        evidence_snippet=curr_sent[:380],
                        page_number=curr_page,
                        previous_page_number=prev_page,
                        change_explanation=(
                            f"Reported exposure rose by {pct_increase:.1f}% year-over-year"
                            + (" with risk-qualifying terms (e.g., unsecured/interest-free/overdue)." if curr_mod else ".")
                        ),
                        score_contribution=contrib,
                        score_reason=f"Related-party exposure grew +{pct_increase:.1f}% (threshold >=25-50%).",
                        confidence_level="high" if curr_mod else "medium",
                        alternative_explanations=[
                            "Centralized group treasury / cash-pooling arrangement with wholly owned operating subsidiaries.",
                            "Planned capex, project SPV funding, or acquisition bridge financing approved by the Audit Committee.",
                        ],
                    )
                )
        elif curr_mod and not prev_mod:
            contrib = round(weight * 0.85, 2)
            raw_score += contrib
            signals.append(
                RPTSignal(
                    title=f"Newly Disclosed Risk Terms in {label}",
                    severity="high",
                    previous_observation=prev_sent[:220] if prev_sent else "No unsecured/overdue/impairment modifiers noted.",
                    current_observation=curr_sent[:240],
                    evidence_snippet=curr_sent[:380],
                    page_number=curr_page,
                    previous_page_number=prev_page,
                    change_explanation="Related-party note newly introduces risk qualifiers such as unsecured, interest-free, overdue, or doubtful.",
                    score_contribution=contrib,
                    score_reason="Qualitative deterioration in related-party terms without prior-year precedent.",
                    confidence_level="medium",
                    alternative_explanations=[
                        "Enhanced Ind AS 24 disclosure granularity requested by statutory auditors.",
                        "Temporary working-capital support to a subsidiary undergoing project commissioning.",
                    ],
                )
            )
        elif prev_amt is None and curr_amt is not None and curr_amt >= 100.0:
            contrib = round(weight * 0.55, 2)
            raw_score += contrib
            signals.append(
                RPTSignal(
                    title=f"Newly Reported Exposure in {label}",
                    severity="moderate",
                    previous_observation="No comparable figure detected in prior-year RPT note.",
                    current_observation=f"Disclosed figure ~{curr_amt:,.2f}: {curr_sent[:200]}",
                    evidence_snippet=curr_sent[:380],
                    page_number=curr_page,
                    previous_page_number=prev_page,
                    change_explanation="Material related-party exposure appears without a clear prior-year baseline.",
                    score_contribution=contrib,
                    score_reason="Newly appearing RPT exposure exceeding 100 units (requires analyst verification of units/scope).",
                    confidence_level="low",
                    alternative_explanations=[
                        "New subsidiary incorporation or business reorganization bringing inter-company balances into scope.",
                        "Unit scaling or table layout change between years.",
                    ],
                )
            )

    return round(min(100.0, raw_score), 2), signals
