"""Phase 4: Transparent 0-100 Forensic Scoring Engine and Ablation Aggregator."""

from dataclasses import dataclass, field

from app.core.config import settings
from app.services.accounting_policy_analyzer import analyze_accounting_policies
from app.services.auditor_analyzer import analyze_auditor_changes
from app.services.contingent_liability_analyzer import analyze_contingent_liabilities
from app.services.financial_analyzer import RatioComparison, analyze_financial_ratios
from app.services.nlp_analyzer import analyze_financial_language
from app.services.related_party_analyzer import analyze_related_party_transactions
from app.services.section_classifier import IdentifiedSection
from app.services.text_comparator import compare_section_texts


CATEGORY_WEIGHTS: dict[str, float] = {
    "auditor_concerns": 0.25,
    "related_party": 0.15,
    "accounting_policies": 0.15,
    "contingent_liabilities": 0.15,
    "financial_language": 0.15,
    "financial_ratios": 0.15,
}


def interpret_score_band(score: float) -> str:
    """Map 0-100 score to provisional warning-signal band (never fraud probability)."""
    if score < 20.0:
        return "0-19: Low number of detected warning signals"
    if score < 40.0:
        return "20-39: Limited warning signals"
    if score < 60.0:
        return "40-59: Moderate warning signals"
    if score < 80.0:
        return "60-79: Elevated warning signals"
    return "80-100: High concentration of warning signals"


@dataclass
class UnifiedFlag:
    """Normalized forensic flag ready for DB persistence and UI evidence viewer."""

    category: str
    severity: str
    title: str
    previous_observation: str
    current_observation: str
    evidence_snippet: str
    page_number: int | None
    previous_page_number: int | None
    section_name: str
    change_explanation: str
    score_contribution: float
    score_reason: str
    confidence_level: str
    alternative_explanations: list[str] = field(default_factory=list)
    is_extraction_warning: bool = False


@dataclass
class ForensicAssessmentResult:
    """Complete output of comparing two annual reports."""

    overall_score: float
    risk_band: str
    extraction_confidence: float
    is_low_quality_warning: bool
    category_scores: dict[str, float]
    section_diffs: list[dict]
    model_comparison: dict
    summary: str
    flags: list[UnifiedFlag]
    metrics: list[RatioComparison]


def run_forensic_comparison(
    prev_sections_list: list[IdentifiedSection],
    curr_sections_list: list[IdentifiedSection],
    prev_quality: float,
    curr_quality: float,
    prev_scope: str = "consolidated",
    curr_scope: str = "consolidated",
) -> ForensicAssessmentResult:
    """Execute all 6 forensic modules, text comparison, and transparent scoring."""
    prev_sections = {s.section_type: s for s in prev_sections_list}
    curr_sections = {s.section_type: s for s in curr_sections_list}

    extraction_confidence = round(min(prev_quality, curr_quality), 3)
    low_quality = extraction_confidence < settings.min_extraction_quality

    # Section-by-section side-by-side comparison
    all_section_types = sorted(set(prev_sections.keys()) | set(curr_sections.keys()))
    section_diffs: list[dict] = []
    flags: list[UnifiedFlag] = []

    if low_quality:
        flags.append(
            UnifiedFlag(
                category="auditor_concerns",
                severity="low",
                title="Extraction Quality Warning (Low PDF Readability)",
                previous_observation=f"Prior report extraction quality: {prev_quality:.2f}",
                current_observation=f"Current report extraction quality: {curr_quality:.2f}",
                evidence_snippet="One or both PDFs contain scanned or poorly encoded pages below reliability threshold.",
                page_number=1,
                previous_page_number=1,
                section_name="Document Extraction Gate",
                change_explanation="Missing or garbled text is explicitly flagged and NOT treated as a suspicious omission.",
                score_contribution=0.0,
                score_reason="Diagnostic warning only (0 points added to suspicion score).",
                confidence_level="high",
                alternative_explanations=["Scanned filing or legacy PDF font encoding without embedded text layer."],
                is_extraction_warning=True,
            )
        )

    if prev_scope != curr_scope and "unspecified" not in {prev_scope, curr_scope}:
        flags.append(
            UnifiedFlag(
                category="financial_ratios",
                severity="low",
                title="Statement Scope Mismatch Notice",
                previous_observation=f"Detected scope: {prev_scope}",
                current_observation=f"Detected scope: {curr_scope}",
                evidence_snippet="Standalone vs. Consolidated scope differs between uploaded PDFs.",
                page_number=1,
                previous_page_number=1,
                section_name="Financial Statements",
                change_explanation="Verify that consolidated statements are compared with consolidated statements.",
                score_contribution=0.0,
                score_reason="Diagnostic comparability notice (0 points added).",
                confidence_level="medium",
                alternative_explanations=["One upload may be a standalone-only regulatory filing."],
                is_extraction_warning=True,
            )
        )

    for sec_type in all_section_types:
        p_sec = prev_sections.get(sec_type)
        c_sec = curr_sections.get(sec_type)
        if p_sec and c_sec:
            diff = compare_section_texts(
                section_type=sec_type,
                title=c_sec.title,
                prev_text=p_sec.text_content,
                curr_text=c_sec.text_content,
                prev_start_page=p_sec.start_page,
                prev_end_page=p_sec.end_page,
                curr_start_page=c_sec.start_page,
                curr_end_page=c_sec.end_page,
                prev_quality=p_sec.extraction_quality,
                curr_quality=c_sec.extraction_quality,
                min_quality=settings.min_extraction_quality,
            )
            section_diffs.append(
                {
                    "section_type": diff.section_type,
                    "title": diff.title,
                    "previous_pages": diff.previous_pages,
                    "current_pages": diff.current_pages,
                    "similarity_ratio": diff.similarity_ratio,
                    "extraction_reliable": diff.extraction_reliable,
                    "note": diff.note,
                    "added_sentences": [{"page": s.page_number, "text": s.text} for s in diff.added_sentences[:15]],
                    "removed_sentences": [{"page": s.page_number, "text": s.text} for s in diff.removed_sentences[:15]],
                }
            )
        else:
            present = c_sec or p_sec
            section_diffs.append(
                {
                    "section_type": sec_type,
                    "title": present.title if present else sec_type,
                    "previous_pages": f"pp.{p_sec.start_page}-{p_sec.end_page}" if p_sec else "Not matched",
                    "current_pages": f"pp.{c_sec.start_page}-{c_sec.end_page}" if c_sec else "Not matched",
                    "similarity_ratio": 0.0,
                    "extraction_reliable": False,
                    "note": "Section present in only one year's extracted structure; omitted from automatic diff penalty.",
                    "added_sentences": [],
                    "removed_sentences": [],
                }
            )

    # Execute 6 specialized forensic modules
    aud_score, aud_signals = analyze_auditor_changes(prev_sections, curr_sections)
    rpt_score, rpt_signals = analyze_related_party_transactions(prev_sections, curr_sections)
    pol_score, pol_signals = analyze_accounting_policies(prev_sections, curr_sections)
    cl_score, cl_signals = analyze_contingent_liabilities(prev_sections, curr_sections)
    nlp_score, nlp_signals, nlp_meta = analyze_financial_language(prev_sections, curr_sections)
    fin_score, ratio_comparisons, fin_signals, ml_meta = analyze_financial_ratios(prev_sections, curr_sections)

    def _append_signals(cat: str, sec_label: str, items: list):
        for sig in items:
            flags.append(
                UnifiedFlag(
                    category=cat,
                    severity=sig.severity,
                    title=sig.title,
                    previous_observation=sig.previous_observation,
                    current_observation=sig.current_observation,
                    evidence_snippet=sig.evidence_snippet,
                    page_number=sig.page_number,
                    previous_page_number=sig.previous_page_number,
                    section_name=sec_label,
                    change_explanation=sig.change_explanation,
                    score_contribution=sig.score_contribution,
                    score_reason=sig.score_reason,
                    confidence_level=sig.confidence_level,
                    alternative_explanations=sig.alternative_explanations,
                )
            )

    _append_signals("auditor_concerns", "Independent Auditor's Report / KAM", aud_signals)
    _append_signals("related_party", "Related Party Transactions", rpt_signals)
    _append_signals("accounting_policies", "Significant Accounting Policies", pol_signals)
    _append_signals("contingent_liabilities", "Contingent Liabilities", cl_signals)
    _append_signals("financial_language", "MD&A / Corporate Governance / Notes", nlp_signals)
    _append_signals("financial_ratios", "Financial Statements & Ratios", fin_signals)

    category_scores = {
        "auditor_concerns": aud_score,
        "related_party": rpt_score,
        "accounting_policies": pol_score,
        "contingent_liabilities": cl_score,
        "financial_language": nlp_score,
        "financial_ratios": fin_score,
    }

    weighted_total = sum(category_scores[k] * CATEGORY_WEIGHTS[k] for k in CATEGORY_WEIGHTS)
    overall_score = round(min(100.0, weighted_total), 2)
    risk_band = interpret_score_band(overall_score)

    # Ablation comparison across Rule-Based, NLP-Based, ML Anomaly, and Combined models
    rule_only_score = round(
        0.30 * aud_score
        + 0.18 * rpt_score
        + 0.18 * pol_score
        + 0.18 * cl_score
        + 0.16 * ml_meta["rule_ratio_score"],
        2,
    )
    nlp_only_score = nlp_score
    ml_only_score = ml_meta["isolation_forest_score"]

    model_comparison = {
        "rule_based_score": rule_only_score,
        "nlp_based_score": nlp_only_score,
        "ml_anomaly_score": ml_only_score,
        "combined_score": overall_score,
        "nlp_details": nlp_meta,
        "ml_details": ml_meta,
    }

    non_diag_flags = [f for f in flags if not f.is_extraction_warning]
    summary = (
        f"Composite warning score: {overall_score:.1f}/100 ({risk_band}). "
        f"Identified {len(non_diag_flags)} substantive change signal(s) across 6 forensic modules "
        f"(extraction confidence {extraction_confidence:.2f}). Score reflects concentration of "
        f"disclosed risk/ratio changes and is not a probability of fraud."
    )

    return ForensicAssessmentResult(
        overall_score=overall_score,
        risk_band=risk_band,
        extraction_confidence=extraction_confidence,
        is_low_quality_warning=low_quality,
        category_scores=category_scores,
        section_diffs=section_diffs,
        model_comparison=model_comparison,
        summary=summary,
        flags=flags,
        metrics=ratio_comparisons,
    )
