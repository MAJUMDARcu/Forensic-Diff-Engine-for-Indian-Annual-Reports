"""Module C: Accounting Policy Change analyzer distinguishing Ind AS transitions from discretionary shifts."""

from dataclasses import dataclass, field
import re

from app.services.section_classifier import IdentifiedSection
from app.services.text_comparator import extract_sentences_with_pages


@dataclass
class PolicySignal:
    """Structured finding from accounting policy comparison."""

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


POLICY_AREAS: list[tuple[str, str, re.Pattern[str], float]] = [
    (
        "revenue_recognition",
        "Revenue Recognition Policy",
        re.compile(r"\brevenue\s+recognition|recogni[sz]e\s+revenue|point\s+in\s+time|over\s+time\b", re.I),
        26.0,
    ),
    (
        "depreciation",
        "Depreciation & Useful Life Estimates",
        re.compile(r"\b(?:depreciation|amorti[sz]ation|useful\s+life|straight[- ]line|written\s+down\s+value)\b", re.I),
        24.0,
    ),
    (
        "inventory_valuation",
        "Inventory Valuation Method",
        re.compile(r"\b(?:inventory|inventories|fifo|weighted\s+average|net\s+realis?able\s+value)\b", re.I),
        18.0,
    ),
    (
        "lease_accounting",
        "Lease Accounting & Right-of-Use Assets",
        re.compile(r"\b(?:lease\s+liabilit|right[- ]of[- ]use|operating\s+lease|finance\s+lease)\b", re.I),
        18.0,
    ),
    (
        "asset_impairment",
        "Asset Impairment & Expected Credit Loss (ECL)",
        re.compile(r"\b(?:impairment\s+of\s+assets|recoverable\s+amount|expected\s+credit\s+loss|ecl\s+model)\b", re.I),
        24.0,
    ),
    (
        "provisioning",
        "Provisioning & NPA / Write-off Policy",
        re.compile(r"\b(?:provision\s+for\s+doubtful|non[- ]performing|write[- ]off\s+policy|provisioning\s+norms)\b", re.I),
        24.0,
    ),
    (
        "financial_instruments",
        "Financial Instrument Classification & Fair Valuation",
        re.compile(r"\b(?:fair\s+value\s+through|fvtpl|fvoci|amorti[sz]ed\s+cost|financial\s+instruments?)\b", re.I),
        20.0,
    ),
]

CHANGE_CUE_RE = re.compile(
    r"\b(?:changed|revised|modified|reassessed|reclassified|extended\s+the\s+useful\s+life| prospectively|retrospectively|impact\s+of\s+change|earlier|hitherto)\b",
    re.I,
)
STATUTORY_INDAS_RE = re.compile(
    r"\b(?:ind\s*as\s*115|ind\s*as\s*116|ind\s*as\s*109|mandatory|mca\s+notification|notified\s+by\s+ministry\s+of\s+corporate\s+affairs)\b",
    re.I,
)


def analyze_accounting_policies(
    prev_sections: dict[str, IdentifiedSection],
    curr_sections: dict[str, IdentifiedSection],
) -> tuple[float, list[PolicySignal]]:
    """Detect material changes in Significant Accounting Policies while separating statutory Ind AS adoption."""
    prev_pol = prev_sections.get("accounting_policies") or prev_sections.get("notes_to_accounts")
    curr_pol = curr_sections.get("accounting_policies") or curr_sections.get("notes_to_accounts")

    if not curr_pol:
        return 0.0, []

    prev_sents = extract_sentences_with_pages(prev_pol.text_content, prev_pol.start_page) if prev_pol else []
    curr_sents = extract_sentences_with_pages(curr_pol.text_content, curr_pol.start_page)

    signals: list[PolicySignal] = []
    raw_score = 0.0

    for _key, label, area_pat, base_weight in POLICY_AREAS:
        curr_area_sents = [s for s in curr_sents if area_pat.search(s.text)]
        if not curr_area_sents:
            continue

        prev_area_sents = [s for s in prev_sents if area_pat.search(s.text)]
        change_sents = [s for s in curr_area_sents if CHANGE_CUE_RE.search(s.text)]

        if not change_sents:
            continue

        top = change_sents[0]
        is_statutory = bool(STATUTORY_INDAS_RE.search(top.text))

        if is_statutory:
            # Mandatory Ind AS transitions (e.g. Ind AS 115 / 116) should NOT automatically be treated as suspicious
            contrib = round(base_weight * 0.25, 2)
            severity = "low"
            reason = f"Policy change in {label} explicitly cites mandatory Ind AS / MCA statutory transition."
            explanation = (
                f"Company updated {label} citing statutory Ind AS adoption. "
                "Requires quantitative comparability adjustment rather than assuming discretionary manipulation."
            )
            alts = [
                "Mandatory statutory transition (e.g., Ind AS 115 in FY 2018-19 or Ind AS 116 in FY 2019-20) applicable across all listed peers.",
            ]
        else:
            contrib = base_weight
            severity = "high" if base_weight >= 24.0 else "moderate"
            reason = f"Discretionary change/reassessment cues detected in {label} without explicit statutory mandate citation."
            explanation = (
                f"Detected explicit policy or estimate modification in {label} "
                "(e.g., useful life extension, method change, or reclassification), which can materially alter reported earnings."
            )
            alts = [
                "Technical engineering reassessment of asset useful lives following plant/fleet overhaul.",
                "Audit committee alignment with updated industry peer accounting conventions.",
            ]

        raw_score += contrib
        prev_obs = prev_area_sents[0].text[:240] if prev_area_sents else "No explicit change cue in prior-year policy."
        prev_page = prev_area_sents[0].page_number if prev_area_sents else None

        signals.append(
            PolicySignal(
                title=f"{'Statutory Transition' if is_statutory else 'Discretionary Change'} in {label}",
                severity=severity,
                previous_observation=prev_obs,
                current_observation=top.text[:260],
                evidence_snippet=top.text[:400],
                page_number=top.page_number,
                previous_page_number=prev_page,
                change_explanation=explanation,
                score_contribution=contrib,
                score_reason=reason,
                confidence_level="medium" if is_statutory else "high",
                alternative_explanations=alts,
            )
        )

    return round(min(100.0, raw_score), 2), signals
