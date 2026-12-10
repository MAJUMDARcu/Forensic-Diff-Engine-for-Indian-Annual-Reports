"""Module A: Independent Auditor's Report, KAM, Going Concern, and IFC analyzer."""

from dataclasses import dataclass, field
import re

from app.services.section_classifier import IdentifiedSection
from app.services.text_comparator import extract_sentences_with_pages


@dataclass
class AuditorSignal:
    """Structured finding from auditor section comparison."""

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


AUDITOR_CHECKS: list[dict] = [
    {
        "key": "adverse_or_disclaimer",
        "title": "Adverse Opinion or Disclaimer of Opinion",
        "severity": "critical",
        "weight": 42.0,
        "patterns": [
            re.compile(r"\badverse\s+opinion\b", re.I),
            re.compile(r"\bdo\s+not\s+give\s+a\s+true\s+and\s+fair\s+view\b", re.I),
            re.compile(r"\bdisclaimer\s+of\s+opinion\b", re.I),
            re.compile(r"\bdo\s+not\s+express\s+an\s+opinion\b", re.I),
            re.compile(r"\bunable\s+to\s+obtain\s+sufficient\s+appropriate\s+audit\s+evidence\b", re.I),
        ],
        "alternatives": [
            "Temporary audit evidence disruption during corporate restructuring, insolvency admission, or regulatory takeover.",
            "Scope limitation at an overseas or newly acquired subsidiary awaiting local statutory audit completion.",
        ],
    },
    {
        "key": "qualified_opinion",
        "title": "Qualified Audit Opinion / Basis for Qualified Opinion",
        "severity": "high",
        "weight": 32.0,
        "patterns": [
            re.compile(r"\bbasis\s+for\s+qualified\s+opinion\b", re.I),
            re.compile(r"\bqualified\s+opinion\b", re.I),
            re.compile(r"\bexcept\s+for\s+the\s+(?:possible\s+)?effects?\s+of\s+the\s+matter\b", re.I),
        ],
        "alternatives": [
            "Isolated valuation disagreement on a specific legacy asset or pending tax/arbitration matter.",
            "Timing difference in external confirmations around fiscal year-end.",
        ],
    },
    {
        "key": "going_concern",
        "title": "Material Uncertainty Related to Going Concern",
        "severity": "critical",
        "weight": 30.0,
        "patterns": [
            re.compile(r"\bmaterial\s+uncertainty\s+related\s+to\s+going\s+concern\b", re.I),
            re.compile(r"\bsubstantial\s+doubt\s+(?:about|on)\s+the\s+company['’]?s\s+ability\s+to\s+continue\s+as\s+a\s+going\s+concern\b", re.I),
            re.compile(r"\bability\s+to\s+continue\s+as\s+a\s+going\s+concern\b", re.I),
        ],
        "alternatives": [
            "Standard SA 570 disclosure included conservatively while refinancing or equity infusion is already approved post year-end.",
            "Cyclical industry downturn where parent-company letter of support mitigates immediate liquidity risk.",
        ],
    },
    {
        "key": "emphasis_of_matter",
        "title": "Emphasis of Matter Paragraph Introduced or Expanded",
        "severity": "moderate",
        "weight": 18.0,
        "patterns": [
            re.compile(r"\bemphasis\s+of\s+matter\b", re.I),
            re.compile(r"\bdraw\s+attention\s+to\s+note\b", re.I),
        ],
        "alternatives": [
            "Auditor highlighting a major statutory merger, demerger, or mandatory accounting standard transition (not a modified opinion).",
            "Disclosure of significant subsequent event already transparently detailed in financial notes.",
        ],
    },
    {
        "key": "ifc_weakness",
        "title": "Internal Financial Control (IFC) / CARO Observation",
        "severity": "high",
        "weight": 22.0,
        "patterns": [
            re.compile(r"\bmaterial\s+weakness(?:es)?\s+(?:in|identified)\s+(?:internal\s+)?(?:financial\s+)?controls?\b", re.I),
            re.compile(r"\binternal\s+financial\s+controls?\s+(?:were|was)\s+not\s+operating\s+effectively\b", re.I),
            re.compile(r"\bdefault(?:ed)?\s+in\s+repayment\s+of\s+(?:loans|dues|borrowings)\b", re.I),
            re.compile(r"\bcaro\b.*\b(?:default|delay|fraud|undisputed\s+statutory\s+dues)\b", re.I),
        ],
        "alternatives": [
            "ERP migration or newly acquired subsidiary integration temporarily creating control documentation gaps.",
            "Minor statutory payment delay caused by portal/technical issues resolved shortly after balance sheet date.",
        ],
    },
    {
        "key": "kam_escalation",
        "title": "New or Escalated Key Audit Matter (KAM)",
        "severity": "moderate",
        "weight": 14.0,
        "patterns": [
            re.compile(r"\bkey\s+audit\s+matters?\b", re.I),
            re.compile(r"\brecoverability\s+of\s+(?:loans|advances|inter-corporate|receivables|goodwill)\b", re.I),
            re.compile(r"\bexpected\s+credit\s+loss(?:es)?\b", re.I),
            re.compile(r"\bvaluation\s+of\s+(?:unquoted|illiquid|level\s*3)\s+investments\b", re.I),
        ],
        "alternatives": [
            "First-time applicability of SA 701 KAM reporting or routine audit focus on inherently judgmental estimates.",
            "Sector-wide regulatory focus (e.g., ECL provisioning under Ind AS 109) without company-specific impairment.",
        ],
    },
    {
        "key": "auditor_resignation_turnover",
        "title": "Statutory Auditor Resignation / Midterm Casual Vacancy",
        "severity": "high",
        "weight": 26.0,
        "patterns": [
            re.compile(r"\bresignation\s+of\s+(?:the\s+)?(?:previous|erstwhile|statutory)\s+auditor\b", re.I),
            re.compile(r"\bcasual\s+vacancy\s+caused\s+by\s+resignation\b|\badt[- ]?3\b", re.I),
        ],
        "alternatives": [
            "Mandatory 5/10-year audit rotation under Section 139(2) of the Companies Act, 2013 or merger of audit firm.",
            "Commercial fee/capacity realignment prior to audit engagement.",
        ],
    },
]

NEGATION_RE = re.compile(
    r"\b(?:no\s+material\s+weakness(?:es)?|did\s+not\s+identify\s+any\s+material\s+weakness|not\s+modified|"
    r"not\s+qualified|unmodified\s+opinion|no\s+default|no\s+fraud|nothing\s+has\s+come\s+to\s+our\s+attention|"
    r"no\s+material\s+uncertainty\s+(?:exists|related)|responsibilities\s+of\s+management\s+for\s+going\s+concern|"
    r"operating\s+effectively\s+as\s+at)\b",
    re.I,
)


@dataclass
class AuditorOpinionClassification:
    """Structured multi-label classification of a single year's Independent Auditor's Report."""

    primary_opinion: str  # unmodified | qualified | adverse | disclaimer
    detected_labels: set[str]
    is_unmodified: bool
    is_qualified: bool
    is_adverse: bool
    is_disclaimer: bool
    has_going_concern: bool
    has_emphasis_of_matter: bool
    has_key_audit_matters: bool
    has_ifc_weakness: bool
    has_auditor_resignation: bool


def classify_auditor_report(text: str, default_page: int = 1) -> AuditorOpinionClassification:
    """Classify an Independent Auditor's Report across opinion & remark categories while filtering SA boilerplate."""
    sents = extract_sentences_with_pages(text, default_page)
    matched_keys: set[str] = set()
    for item in sents:
        if NEGATION_RE.search(item.text):
            continue
        for check in AUDITOR_CHECKS:
            if any(p.search(item.text) for p in check["patterns"]):
                matched_keys.add(check["key"])

    is_adverse = "adverse_or_disclaimer" in matched_keys and bool(
        re.search(r"\badverse\s+opinion\b|\bdo\s+not\s+give\s+a\s+true\s+and\s+fair\s+view\b", text, re.I)
    )
    is_disclaimer = "adverse_or_disclaimer" in matched_keys and not is_adverse
    is_qualified = "qualified_opinion" in matched_keys
    has_gc = "going_concern" in matched_keys
    has_eom = "emphasis_of_matter" in matched_keys
    has_kam = "kam_escalation" in matched_keys
    has_ifc = "ifc_weakness" in matched_keys
    has_resign = "auditor_resignation_turnover" in matched_keys

    if is_disclaimer:
        primary = "disclaimer"
    elif is_adverse:
        primary = "adverse"
    elif is_qualified:
        primary = "qualified"
    else:
        primary = "unmodified"

    labels: set[str] = {primary}
    if has_gc:
        labels.add("going_concern")
    if has_eom:
        labels.add("emphasis_of_matter")
    if has_kam:
        labels.add("key_audit_matters")
    if has_ifc:
        labels.add("ifc_weakness")
    if has_resign:
        labels.add("auditor_resignation")

    return AuditorOpinionClassification(
        primary_opinion=primary,
        detected_labels=labels,
        is_unmodified=(primary == "unmodified"),
        is_qualified=is_qualified,
        is_adverse=is_adverse,
        is_disclaimer=is_disclaimer,
        has_going_concern=has_gc,
        has_emphasis_of_matter=has_eom,
        has_key_audit_matters=has_kam,
        has_ifc_weakness=has_ifc,
        has_auditor_resignation=has_resign,
    )


def _find_matching_sentences(section: IdentifiedSection | None, patterns: list[re.Pattern[str]]) -> list[tuple[int, str]]:
    if not section:
        return []
    hits: list[tuple[int, str]] = []
    for item in extract_sentences_with_pages(section.text_content, section.start_page):
        if NEGATION_RE.search(item.text):
            continue
        if any(p.search(item.text) for p in patterns):
            hits.append((item.page_number, item.text))
    return hits


def analyze_auditor_changes(
    prev_sections: dict[str, IdentifiedSection],
    curr_sections: dict[str, IdentifiedSection],
) -> tuple[float, list[AuditorSignal]]:
    """Compare Independent Auditor's Report and Key Audit Matters across consecutive years."""
    prev_aud = prev_sections.get("independent_auditors_report")
    curr_aud = curr_sections.get("independent_auditors_report")
    prev_kam = prev_sections.get("key_audit_matters")
    curr_kam = curr_sections.get("key_audit_matters")

    if not curr_aud and not curr_kam:
        return 0.0, []

    # Combine auditor + KAM sections when searching
    def _combined(aud: IdentifiedSection | None, kam: IdentifiedSection | None) -> IdentifiedSection | None:
        if aud and kam and aud.start_page != kam.start_page:
            return IdentifiedSection(
                section_type="independent_auditors_report",
                title="Independent Auditor's Report & KAM",
                start_page=aud.start_page,
                end_page=max(aud.end_page, kam.end_page),
                extraction_quality=min(aud.extraction_quality, kam.extraction_quality),
                word_count=aud.word_count + kam.word_count,
                text_content=f"{aud.text_content}\n\n{kam.text_content}",
            )
        return aud or kam

    prev_comb = _combined(prev_aud, prev_kam)
    curr_comb = _combined(curr_aud, curr_kam)

    signals: list[AuditorSignal] = []
    raw_score = 0.0

    for check in AUDITOR_CHECKS:
        prev_hits = _find_matching_sentences(prev_comb, check["patterns"])
        curr_hits = _find_matching_sentences(curr_comb, check["patterns"])

        if not curr_hits:
            continue

        prev_count = len(prev_hits)
        curr_count = len(curr_hits)
        newly_introduced = prev_count == 0 and curr_count > 0
        strengthened = curr_count > prev_count and prev_count > 0

        # Always surface critical/high audit opinions even if persistent, with higher weight if new
        if newly_introduced:
            contrib = check["weight"]
            reason = f"Newly introduced {check['title']} in current year (absent in prior year)."
            conf = "high"
        elif strengthened:
            contrib = round(check["weight"] * 0.75, 2)
            reason = f"{check['title']} references expanded from {prev_count} to {curr_count} occurrences."
            conf = "high"
        elif check["severity"] in {"critical", "high"}:
            contrib = round(check["weight"] * 0.5, 2)
            reason = f"Persistent {check['title']} maintained across both fiscal years."
            conf = "medium"
        else:
            continue

        raw_score += contrib
        curr_page, curr_snippet = curr_hits[0]
        prev_page = prev_hits[0][0] if prev_hits else None
        prev_obs = prev_hits[0][1][:260] if prev_hits else "No corresponding concern identified in prior year's Auditor Report."

        signals.append(
            AuditorSignal(
                title=check["title"],
                severity=check["severity"],
                previous_observation=prev_obs,
                current_observation=curr_snippet[:280],
                evidence_snippet=curr_snippet[:400],
                page_number=curr_page,
                previous_page_number=prev_page,
                change_explanation=(
                    f"{check['title']} {'appeared for the first time' if newly_introduced else 'intensified or persisted'} "
                    f"in the current year's statutory audit disclosures."
                ),
                score_contribution=contrib,
                score_reason=reason,
                confidence_level=conf,
                alternative_explanations=check["alternatives"],
            )
        )

    return round(min(100.0, raw_score), 2), signals
