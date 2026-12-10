"""Module C: Accounting Policy Change analyzer distinguishing Ind AS transitions and boilerplate from substantive shifts."""

from dataclasses import dataclass, field
import re

from app.services.section_classifier import IdentifiedSection
from app.services.text_comparator import _normalize_for_match, extract_sentences_with_pages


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
        re.compile(r"\brevenue\s+recognition|recogni[sz]e[ds]?\s+revenue|point\s+in\s+time|over\s+time|performance\s+obligation\b", re.I),
        26.0,
    ),
    (
        "depreciation",
        "Depreciation & Useful Life Estimates",
        re.compile(r"\b(?:depreciation|amorti[sz]ation|useful\s+li(?:fe|ves)|straight[- ]line|written\s+down\s+value|wdv|slm)\b", re.I),
        24.0,
    ),
    (
        "inventory_valuation",
        "Inventory Valuation Method",
        re.compile(r"\b(?:inventory|inventories|fifo|first[- ]in[- ]first[- ]out|weighted\s+average|net\s+realis?able\s+value)\b", re.I),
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
        re.compile(r"\b(?:impairment\s+of\s+assets|recoverable\s+amount|expected\s+credit\s+loss|ecl\s+model|value\s+in\s+use|cash[- ]generating\s+unit)\b", re.I),
        24.0,
    ),
    (
        "provisioning",
        "Provisioning & NPA / Write-off Policy",
        re.compile(r"\b(?:provision\s+for\s+doubtful|non[- ]performing|write[- ]off\s+policy|provisioning\s+norms|warranty\s+provision)\b", re.I),
        24.0,
    ),
    (
        "financial_instruments",
        "Financial Instrument Classification & Fair Valuation",
        re.compile(r"\b(?:fair\s+value\s+through|fvtpl|fvoci|amorti[sz]ed\s+cost|financial\s+instruments?|hedge\s+accounting)\b", re.I),
        20.0,
    ),
    (
        "accounting_estimates",
        "Critical Accounting Estimates & Actuarial Assumptions",
        re.compile(r"\b(?:accounting\s+estimates?|discount\s+rate|actuarial\s+assumptions?|residual\s+value|salvage\s+value|escalation\s+rate)\b", re.I),
        22.0,
    ),
]

METHOD_CONTRAST_GROUPS: dict[str, list[tuple[str, re.Pattern[str]]]] = {
    "depreciation": [
        ("straight_line", re.compile(r"\b(?:straight[- ]line|slm)\b", re.I)),
        ("wdv", re.compile(r"\b(?:written\s+down\s+value|wdv|reducing\s+balance)\b", re.I)),
    ],
    "inventory_valuation": [
        ("fifo", re.compile(r"\b(?:fifo|first[- ]in[- ]first[- ]out)\b", re.I)),
        ("weighted_avg", re.compile(r"\bweighted\s+average\b", re.I)),
    ],
    "revenue_recognition": [
        ("point_in_time", re.compile(r"\bpoint\s+in\s+time|upon\s+delivery\b", re.I)),
        ("over_time", re.compile(r"\bover\s+time|percentage\s+of\s+completion\b", re.I)),
    ],
    "financial_instruments": [
        ("amortised_cost", re.compile(r"\bamorti[sz]ed\s+cost\b", re.I)),
        ("fvtpl", re.compile(r"\b(?:fvtpl|fair\s+value\s+through\s+profit)\b", re.I)),
        ("fvoci", re.compile(r"\b(?:fvoci|fair\s+value\s+through\s+other\s+comprehensive)\b", re.I)),
    ],
}

CHANGE_CUE_RE = re.compile(
    r"\b(?:changed|revised|modified|reassessed|reclassified|extended\s+the\s+useful\s+life|"
    r"prospectively|retrospectively|impact\s+of\s+change|earlier|hitherto|transitioned\s+from|replaced)\b",
    re.I,
)
STATUTORY_INDAS_RE = re.compile(
    r"\b(?:ind\s*as\s*115|ind\s*as\s*116|ind\s*as\s*109|mandatory|mca\s+notification|notified\s+by\s+ministry\s+of\s+corporate\s+affairs|schedule\s+ii\s+effective)\b",
    re.I,
)
BENIGN_POLICY_RE = re.compile(
    r"\b(?:no\s+(?:significant|material)\s+change|consistent\s+with\s+(?:the\s+)?(?:previous|prior)\s+year|"
    r"prepared\s+under\s+(?:the\s+)?historical\s+cost\s+convention|reviewed\s+annually\s+with\s+no\s+revision)\b",
    re.I,
)
ESTIMATE_NUM_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*(%|years?|months?|days)\b", re.I)


def _sentence_already_in_prior(norm_curr: str, prev_norms: list[str]) -> bool:
    if norm_curr in prev_norms:
        return True
    c_toks = set(norm_curr.split())
    if len(c_toks) < 4:
        return False
    for pn in prev_norms:
        p_toks = set(pn.split())
        if not p_toks:
            continue
        inter = len(c_toks & p_toks)
        union = len(c_toks) + len(p_toks) - inter
        if union > 0 and (inter / union) >= 0.80:
            return True
    return False


def _detect_silent_method_or_estimate_shift(
    area_key: str,
    prev_area_sents: list,
    curr_area_sents: list,
) -> tuple | None:
    """Detect policy shifts expressed via changed method keywords or numeric estimates without 'changed' cue words."""
    prev_blob = " ".join(s.text for s in prev_area_sents)
    curr_blob = " ".join(s.text for s in curr_area_sents)

    # 1. Method contrast shift (e.g. WDV -> SLM, FIFO -> Weighted Average, Point in Time -> Over Time)
    for _m_key, m_pat in METHOD_CONTRAST_GROUPS.get(area_key, []):
        in_curr = any(m_pat.search(s.text) and not BENIGN_POLICY_RE.search(s.text) for s in curr_area_sents)
        in_prev = bool(m_pat.search(prev_blob))
        if in_curr and not in_prev and prev_area_sents:
            # Verify another conflicting method was previously present
            other_prev = any(
                o_pat.search(prev_blob) for o_key, o_pat in METHOD_CONTRAST_GROUPS.get(area_key, []) if o_key != _m_key
            )
            if other_prev:
                hit = next(s for s in curr_area_sents if m_pat.search(s.text))
                return hit, f"Method transition detected in {area_key} without explicit 'changed' narrative marker."

    # 2. Numeric parameter/estimate revision (useful life years, discount rate %, ECL days)
    prev_nums = {(m.group(2).lower(), m.group(1)) for m in ESTIMATE_NUM_RE.finditer(prev_blob)}
    for cs in curr_area_sents:
        if BENIGN_POLICY_RE.search(cs.text):
            continue
        curr_nums = {(m.group(2).lower(), m.group(1)) for m in ESTIMATE_NUM_RE.finditer(cs.text)}
        for unit, val in curr_nums:
            prior_vals_same_unit = {pv for pu, pv in prev_nums if pu == unit or (unit.startswith("year") and pu.startswith("year"))}
            if prior_vals_same_unit and val not in prior_vals_same_unit:
                return cs, f"Quantitative estimate parameter shifted ({', '.join(sorted(prior_vals_same_unit))} -> {val} {unit})."

    return None


def analyze_accounting_policies(
    prev_sections: dict[str, IdentifiedSection],
    curr_sections: dict[str, IdentifiedSection],
) -> tuple[float, list[PolicySignal]]:
    """Detect substantive changes in Significant Accounting Policies & estimates while filtering statutory/unchanged boilerplate."""
    prev_pol = prev_sections.get("accounting_policies") or prev_sections.get("notes_to_accounts")
    curr_pol = curr_sections.get("accounting_policies") or curr_sections.get("notes_to_accounts")

    if not curr_pol:
        return 0.0, []

    prev_sents = extract_sentences_with_pages(prev_pol.text_content, prev_pol.start_page) if prev_pol else []
    curr_sents = extract_sentences_with_pages(curr_pol.text_content, curr_pol.start_page)

    signals: list[PolicySignal] = []
    raw_score = 0.0

    for area_key, label, area_pat, base_weight in POLICY_AREAS:
        curr_area_sents = [s for s in curr_sents if area_pat.search(s.text) and not BENIGN_POLICY_RE.search(s.text)]
        if not curr_area_sents:
            continue

        prev_area_sents = [s for s in prev_sents if area_pat.search(s.text)]
        prev_norms = [_normalize_for_match(s.text) for s in prev_area_sents]

        # Explicit change cue sentences that did NOT already appear in prior year
        novel_change_sents = [
            s
            for s in curr_area_sents
            if CHANGE_CUE_RE.search(s.text) and not _sentence_already_in_prior(_normalize_for_match(s.text), prev_norms)
        ]

        silent_hit: tuple | None = None
        if not novel_change_sents and prev_area_sents:
            silent_hit = _detect_silent_method_or_estimate_shift(area_key, prev_area_sents, curr_area_sents)

        if not novel_change_sents and not silent_hit:
            continue

        top = novel_change_sents[0] if novel_change_sents else silent_hit[0]
        is_statutory = bool(STATUTORY_INDAS_RE.search(top.text))

        if is_statutory:
            contrib = round(base_weight * 0.25, 2)
            severity = "low"
            reason = f"Policy update in {label} explicitly cites mandatory Ind AS / MCA statutory transition."
            explanation = (
                f"Company updated {label} citing statutory Ind AS adoption. "
                "Requires quantitative comparability adjustment rather than assuming discretionary manipulation."
            )
            alts = [
                "Mandatory statutory transition (e.g., Ind AS 115 in FY 2018-19 or Ind AS 116 in FY 2019-20) applicable across all listed peers.",
            ]
        else:
            contrib = base_weight
            severity = "high" if base_weight >= 22.0 else "moderate"
            reason = (
                silent_hit[1]
                if silent_hit
                else f"Discretionary change/reassessment cues detected in {label} without explicit statutory mandate citation."
            )
            explanation = (
                f"Detected substantive policy or estimate modification in {label} "
                "(e.g., useful life extension, valuation/recognition method switch, or discount rate revision), which can materially alter reported earnings."
            )
            alts = [
                "Technical engineering or actuarial reassessment reviewed by the Audit Committee.",
                "Alignment with updated industry peer accounting conventions.",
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
