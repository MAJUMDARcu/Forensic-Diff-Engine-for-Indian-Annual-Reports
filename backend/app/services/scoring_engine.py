"""Phase 4: Transparent 0-100 Forensic Scoring Engine with Insufficient-Evidence Protection."""

from dataclasses import dataclass, field
from pathlib import Path

from app.core.config import settings
from app.core.logging_config import logger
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
    financial_relevance: str = ""
    recommended_verification: str = ""
    is_extraction_warning: bool = False


@dataclass
class ForensicAssessmentResult:
    """Complete output of comparing two annual reports."""

    overall_score: float
    risk_band: str
    extraction_confidence: float
    financial_data_coverage: float
    financial_extraction_confidence: float
    insufficient_evidence_categories: list[str]
    sector_profile_used: str
    is_low_quality_warning: bool
    category_scores: dict[str, float]
    section_diffs: list[dict]
    model_comparison: dict
    summary: str
    flags: list[UnifiedFlag]
    metrics: list[RatioComparison]
    line_items: list = field(default_factory=list)


def run_forensic_comparison(
    prev_sections_list: list[IdentifiedSection],
    curr_sections_list: list[IdentifiedSection],
    prev_quality: float,
    curr_quality: float,
    prev_scope: str = "consolidated",
    curr_scope: str = "consolidated",
    prev_pdf_path: Path | None = None,
    curr_pdf_path: Path | None = None,
    company_name: str = "Company",
    prev_fiscal_year: str = "Previous FY",
    curr_fiscal_year: str = "Current FY",
    sector_name: str | None = None,
) -> ForensicAssessmentResult:
    """Execute all 6 forensic modules, text comparison, and evidence-protected scoring."""
    prev_sections = {s.section_type: s for s in prev_sections_list}
    curr_sections = {s.section_type: s for s in curr_sections_list}

    doc_extraction_confidence = round(min(prev_quality, curr_quality), 3)
    low_quality = doc_extraction_confidence < settings.min_extraction_quality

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
                financial_relevance="Low text quality prevents reliable automated diffing and risks overlooking disclosures in affected pages.",
                recommended_verification="Inspect original PDF page images and verify key financial schedules manually.",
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

    insufficient_categories: list[str] = []
    module_errors: list[str] = []

    def _run_module_safe(cat_key: str, sec_label: str, fn, default_val):
        try:
            return fn()
        except Exception as exc:
            logger.exception("Forensic module '%s' failed cleanly with graceful partial fallback: %s", cat_key, exc)
            if cat_key not in insufficient_categories:
                insufficient_categories.append(cat_key)
            module_errors.append(f"{sec_label}: {type(exc).__name__}")
            flags.append(
                UnifiedFlag(
                    category=cat_key,
                    severity="low",
                    title=f"Partial Result Notice: {sec_label} Module Errored",
                    previous_observation="Module execution interrupted by malformed or non-standard filing content.",
                    current_observation=f"Exception handled gracefully ({type(exc).__name__}); other analytical modules preserved.",
                    evidence_snippet="Individual module isolated to prevent pipeline failure; category excluded from weighting.",
                    page_number=1,
                    previous_page_number=1,
                    section_name=sec_label,
                    change_explanation="Category marked Insufficient Evidence instead of crashing analysis or fabricating zero-risk assumptions.",
                    score_contribution=0.0,
                    score_reason="Excluded cleanly due to module runtime exception.",
                    confidence_level="low",
                    alternative_explanations=["Complex multi-page layout or malformed OCR table structure inside source filing."],
                    financial_relevance="Missing analytical category cannot be relied on as low risk until manually inspected.",
                    recommended_verification=f"Inspect {sec_label} pages in the original PDF filing.",
                    is_extraction_warning=True,
                )
            )
            return default_val

    # Execute 6 specialized forensic modules with graceful partial isolation
    aud_score, aud_signals = _run_module_safe(
        "auditor_concerns", "Independent Auditor's Report / KAM",
        lambda: analyze_auditor_changes(prev_sections, curr_sections),
        (0.0, []),
    )
    rpt_score, rpt_signals = _run_module_safe(
        "related_party", "Related Party Transactions",
        lambda: analyze_related_party_transactions(prev_sections, curr_sections),
        (0.0, []),
    )
    pol_score, pol_signals = _run_module_safe(
        "accounting_policies", "Significant Accounting Policies",
        lambda: analyze_accounting_policies(prev_sections, curr_sections),
        (0.0, []),
    )
    cl_score, cl_signals = _run_module_safe(
        "contingent_liabilities", "Contingent Liabilities",
        lambda: analyze_contingent_liabilities(prev_sections, curr_sections),
        (0.0, []),
    )
    nlp_score, nlp_signals, nlp_meta = _run_module_safe(
        "financial_language", "MD&A / Corporate Governance / Notes",
        lambda: analyze_financial_language(prev_sections, curr_sections),
        (0.0, [], {"semantic_backend": "fallback_error", "semantic_drift": 0.0, "risk_density_delta": 0.0}),
    )
    from app.services.sector_profiles import resolve_sector_profile
    _sec_prof = resolve_sector_profile(sector_name)
    fin_score, ratio_comparisons, fin_signals, ml_meta = _run_module_safe(
        "financial_ratios", "Financial Statements & Ratios",
        lambda: analyze_financial_ratios(
            prev_sections,
            curr_sections,
            prev_pdf_path=prev_pdf_path,
            curr_pdf_path=curr_pdf_path,
            company_name=company_name,
            prev_fiscal_year=prev_fiscal_year,
            curr_fiscal_year=curr_fiscal_year,
            sector_name=sector_name,
        ),
        (
            0.0,
            [],
            [],
            {
                "rule_ratio_score": 0.0,
                "isolation_forest_score": 0.0,
                "financial_data_coverage": 0.0,
                "financial_extraction_confidence": 0.0,
                "insufficient_financial_evidence": True,
                "sector_profile": _sec_prof.sector_key,
                "sector_display_name": _sec_prof.display_name,
                "sector_regulatory_framework": _sec_prof.regulatory_framework,
                "sector_requires_confirmation": _sec_prof.requires_manual_confirmation,
                "sector_warning_indicators": _sec_prof.key_warning_indicators,
                "sector_caveats": _sec_prof.caveats,
                "reporting_basis_prev": prev_scope,
                "reporting_basis_curr": curr_scope,
                "extraction_warnings": ["Financial extraction module errored cleanly; zero fabricated values."],
                "prev_line_items": [],
                "curr_line_items": [],
            },
        ),
    )

    fin_coverage = ml_meta["financial_data_coverage"]
    fin_conf = ml_meta["financial_extraction_confidence"]

    if ml_meta["insufficient_financial_evidence"]:
        if "financial_ratios" not in insufficient_categories:
            insufficient_categories.append("financial_ratios")
        fin_signals = []  # Do not emit unreliable ratio signals
        flags.append(
            UnifiedFlag(
                category="financial_ratios",
                severity="low",
                title="Insufficient Evidence: Financial Statement Extraction Incomplete",
                previous_observation=f"Financial coverage: {fin_coverage*100:.0f}%, basis: {ml_meta['reporting_basis_prev']}",
                current_observation=f"Extraction confidence: {fin_conf*100:.0f}%, basis: {ml_meta['reporting_basis_curr']}",
                evidence_snippet="; ".join(ml_meta.get("extraction_warnings", [])[:3]) or "Required financial tables lacked sufficient confidence or coverage.",
                page_number=1,
                previous_page_number=1,
                section_name="Financial Statements",
                change_explanation="Financial ratio category marked Insufficient Evidence and excluded from composite score weighting so missing/noisy OCR data neither inflates nor suppresses risk.",
                score_contribution=0.0,
                score_reason="Excluded from scoring due to insufficient financial evidence (Task 8 protection).",
                confidence_level="low",
                alternative_explanations=["Scanned financial statement pages with degraded OCR digit legibility."],
                financial_relevance="Incomplete financial table recovery prevents quantitative solvency, liquidity, and cash-flow verification.",
                recommended_verification="Open the Financial Statements Evidence Viewer to inspect statement coverage and confirm key figures from the PDF image.",
                is_extraction_warning=True,
            )
        )

    # Guard critical non-financial note categories against unreadable scans (Requirement 6 & 10)
    critical_sec_checks = [
        ("auditor_concerns", "independent_auditors_report", "Independent Auditor's Report"),
        ("related_party", "related_party_transactions", "Related Party Transactions"),
        ("accounting_policies", "accounting_policies", "Significant Accounting Policies"),
        ("contingent_liabilities", "contingent_liabilities", "Contingent Liabilities"),
    ]
    for cat_key, sec_key, sec_title in critical_sec_checks:
        p_s = prev_sections.get(sec_key)
        c_s = curr_sections.get(sec_key)
        c_status = getattr(c_s, "extraction_status", "ok") if c_s else "absent"
        c_unreadable = bool(c_s and (c_s.extraction_quality < settings.min_extraction_quality or c_status == "unreadable_scan"))
        # Distinguish genuinely absent section vs missing due to low document quality
        c_missing_low_q = bool(c_s is None and low_quality and sec_key != "related_party_transactions" or (c_s is None and low_quality and curr_sections.get("notes_to_accounts") is None))
        if c_unreadable or c_missing_low_q:
            if cat_key not in insufficient_categories:
                insufficient_categories.append(cat_key)
            flags.append(
                UnifiedFlag(
                    category=cat_key,
                    severity="low",
                    title=f"Unreadable or Unverified Section: {sec_title}",
                    previous_observation=(
                        f"{sec_title} extracted (pp.{p_s.start_page}-{p_s.end_page}, q={p_s.extraction_quality:.2f})"
                        if p_s
                        else f"{sec_title} not present in prior filing."
                    ),
                    current_observation=(
                        f"Scan quality {c_s.extraction_quality:.2f} below reliability threshold ({settings.min_extraction_quality:.2f}) [status={c_status}]."
                        if c_s
                        else f"{sec_title} could not be reliably extracted from scanned filing (distinct from an absent disclosure)."
                    ),
                    evidence_snippet="Disclosure could not be verified reliably due to scan noise or degraded OCR; zero-risk score suppressed.",
                    page_number=c_s.start_page if c_s else 1,
                    previous_page_number=p_s.start_page if p_s else None,
                    section_name=sec_title,
                    change_explanation="Category marked Insufficient Evidence rather than awarding a false zero-risk score.",
                    score_contribution=0.0,
                    score_reason="Excluded due to insufficient extraction reliability.",
                    confidence_level="low",
                    alternative_explanations=["Scanned financial note requires higher-resolution OCR or analyst review."],
                    financial_relevance="Missing or unreadable notes cannot be interpreted as the absence of regulatory, related-party, or auditor risks.",
                    recommended_verification=f"Verify {sec_title} directly in the original PDF scan before relying on overall composite scores.",
                    is_extraction_warning=True,
                )
            )

    if prev_scope != curr_scope and "unspecified" not in {prev_scope, curr_scope}:
        basis_note = (
            f"Matched {ml_meta['reporting_basis_curr']} basis across both reports for ratio calculations."
            if ml_meta["reporting_basis_prev"] == ml_meta["reporting_basis_curr"]
            else "Standalone vs. Consolidated scope differs between uploaded PDFs."
        )
        flags.append(
            UnifiedFlag(
                category="financial_ratios",
                severity="low",
                title="Statement Scope Alignment Notice",
                previous_observation=f"Report scope: {prev_scope} (ratios basis: {ml_meta['reporting_basis_prev']})",
                current_observation=f"Report scope: {curr_scope} (ratios basis: {ml_meta['reporting_basis_curr']})",
                evidence_snippet=basis_note,
                page_number=1,
                previous_page_number=1,
                section_name="Financial Statements",
                change_explanation="Document-level scope difference noted separately from matched financial ratio basis.",
                score_contribution=0.0,
                score_reason="Diagnostic comparability notice (0 points added).",
                confidence_level="high",
                alternative_explanations=["One filing includes both standalone and consolidated accounts while the other is standalone-only."],
                financial_relevance="Standalone vs. Consolidated statements reflect different legal entity boundaries and group debt consolidation.",
                recommended_verification="Confirm that all ratio comparisons and note totals match on the same Standalone or Consolidated scope.",
                is_extraction_warning=True,
            )
        )

    def _default_relevance_and_action(cat: str, title: str, sec_label: str) -> tuple[str, str]:
        if cat == "auditor_concerns":
            return (
                "Independent auditor qualifications, going-concern doubts, or control observations directly affect reliability of reported earnings and asset recoverability.",
                f"Verify {sec_label} wording in full and trace cited Note references against subsequent debt servicing or equity infusion disclosures.",
            )
        if cat == "related_party":
            return (
                "Large related-party loans, guarantees, or promoter/subsidiary dues can divert liquidity outside core operations or create contingent group exposure.",
                "Cross-check Ind AS 24 Note tables for Board/Audit Committee approval, arm's-length pricing, interest recovery, and year-end ECL allowances.",
            )
        if cat == "accounting_policies":
            return (
                "Discretionary shifts in revenue recognition, useful lives, provisioning, or impairment alter EBITDA and PAT without underlying cash improvement.",
                "Compare current policy note verbatim against prior year and quantify pre-tax earnings sensitivity if disclosed.",
            )
        if cat == "contingent_liabilities":
            return (
                "Off-balance-sheet tax demands, arbitrations, and guarantees may crystallize into unprovided liabilities under Ind AS 37.",
                "Review Note 37 / Contingent Liabilities schedule for legal counsel assessment, bank guarantee invocations, and deposited pre-deposits.",
            )
        if cat == "financial_language":
            return (
                "Changes in risk narrative, defaults, restructuring, or KMP resignations often precede quantitative financial statement stress.",
                "Inspect corresponding MD&A / Corporate Governance / Note paragraphs and verify stock-exchange LODR Reg. 30 disclosures.",
            )
        return (
            "Material ratio or cash-flow deterioration quantifies solvency, liquidity headroom, or earnings quality shifts.",
            "Inspect extracted statement provenance, verify numerator/denominator notes, and check subsequent quarterly filings.",
        )

    seen_flag_keys: set[tuple[str, str]] = set()

    def _append_signals(cat: str, sec_label: str, items: list):
        for sig in items:
            norm_title = sig.title.strip().lower()
            if (cat, norm_title) in seen_flag_keys:
                continue
            seen_flag_keys.add((cat, norm_title))
            rel_txt, rec_txt = _default_relevance_and_action(cat, sig.title, sec_label)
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
                    financial_relevance=getattr(sig, "financial_relevance", "") or rel_txt,
                    recommended_verification=getattr(sig, "recommended_verification", "") or rec_txt,
                )
            )

    _append_signals("auditor_concerns", "Independent Auditor's Report / KAM", aud_signals)
    _append_signals("related_party", "Related Party Transactions", rpt_signals)
    _append_signals("accounting_policies", "Significant Accounting Policies", pol_signals)
    _append_signals("contingent_liabilities", "Contingent Liabilities", cl_signals)
    _append_signals("financial_language", "MD&A / Corporate Governance / Notes", nlp_signals)
    _append_signals("financial_ratios", "Financial Statements & Ratios", fin_signals)

    # Prevent duplicate cross-module Going Concern inflation if auditor already raised SA 570 Going Concern
    has_auditor_gc = any("going concern" in f.title.lower() for f in flags if f.category == "auditor_concerns")
    if has_auditor_gc:
        dup_nlp_gc = [
            f for f in flags
            if f.category == "financial_language" and "going concern" in f.title.lower() and not f.is_extraction_warning
        ]
        if dup_nlp_gc:
            # Keep evidence note but halve duplicate penalty inside financial_language so Going Concern isn't double-counted cleanly
            deduct = sum(d.score_contribution * 0.5 for d in dup_nlp_gc)
            nlp_score = round(max(0.0, nlp_score - deduct), 2)
            for d in dup_nlp_gc:
                d.score_contribution = round(d.score_contribution * 0.5, 2)
                d.score_reason = f"{d.score_reason} (Deduplicated 50% alongside primary Auditor SA 570 Going Concern signal.)"

    category_scores = {
        "auditor_concerns": aud_score,
        "related_party": rpt_score,
        "accounting_policies": pol_score,
        "contingent_liabilities": cl_score,
        "financial_language": nlp_score,
        "financial_ratios": fin_score,
    }

    # Separate 5 explainable risk dimensions cleanly (distress, governance, accounting, regulatory, disclosure)
    risk_dimensions = {
        "financial_distress": round(min(100.0, 0.70 * fin_score + 0.30 * min(100.0, sum(f.score_contribution for f in flags if f.category == "financial_language" and any(k in f.title.lower() for k in ("liquidity", "default", "refinancing", "restructuring"))))), 2),
        "governance": round(min(100.0, 0.65 * rpt_score + 0.35 * min(100.0, sum(f.score_contribution for f in flags if any(k in f.title.lower() for k in ("control", "resignation", "director", "governance"))))), 2),
        "accounting": round(min(100.0, 0.55 * aud_score + 0.45 * pol_score), 2),
        "regulatory": round(min(100.0, 0.60 * cl_score + 0.40 * min(100.0, sum(f.score_contribution for f in flags if any(k in f.title.lower() for k in ("regulatory", "capital adequacy", "solvency", "tax", "legal"))))), 2),
        "disclosure": round(min(100.0, nlp_score), 2),
    }

    # Renormalize weights strictly across categories with sufficient evidence
    active_weights = {
        k: w for k, w in CATEGORY_WEIGHTS.items() if k not in insufficient_categories
    }
    total_active_weight = sum(active_weights.values()) or 1.0
    weighted_total = sum(category_scores[k] * (w / total_active_weight) for k, w in active_weights.items())
    overall_score = round(min(100.0, weighted_total), 2)
    risk_band = interpret_score_band(overall_score)

    overall_confidence = round(min(doc_extraction_confidence, fin_conf) if fin_coverage > 0 else doc_extraction_confidence, 3)

    # Suppress definitive overall risk classification when critical evidence is missing/unreliable
    if len(insufficient_categories) >= 2 or "auditor_concerns" in insufficient_categories or overall_confidence < 0.45:
        risk_band = f"Provisional / Insufficient Evidence for Definitive Classification ({risk_band})"

    rule_only_score = round(
        0.30 * aud_score
        + 0.18 * rpt_score
        + 0.18 * pol_score
        + 0.18 * cl_score
        + 0.16 * ml_meta["rule_ratio_score"],
        2,
    )

    line_items = ml_meta.pop("prev_line_items", []) + ml_meta.pop("curr_line_items", [])
    model_comparison = {
        "rule_based_score": rule_only_score,
        "nlp_based_score": nlp_score,
        "ml_anomaly_score": ml_meta["isolation_forest_score"],
        "combined_score": overall_score,
        "risk_dimensions": risk_dimensions,
        "nlp_details": nlp_meta,
        "ml_details": ml_meta,
    }

    non_diag_flags = [f for f in flags if not f.is_extraction_warning]
    insufficient_note = (
        f" Excluded insufficient-evidence categories: {', '.join(insufficient_categories)}."
        if insufficient_categories
        else ""
    )
    summary = (
        f"Composite warning score: {overall_score:.1f}/100 ({risk_band}). "
        f"Identified {len(non_diag_flags)} substantive change signal(s) "
        f"(sector profile: {ml_meta['sector_display_name']}, financial coverage: {fin_coverage*100:.0f}%, "
        f"overall confidence: {overall_confidence:.2f}).{insufficient_note} "
        f"Score reflects concentration of disclosed risk/ratio changes and is not a probability of fraud."
    )

    return ForensicAssessmentResult(
        overall_score=overall_score,
        risk_band=risk_band,
        extraction_confidence=overall_confidence,
        financial_data_coverage=fin_coverage,
        financial_extraction_confidence=fin_conf,
        insufficient_evidence_categories=insufficient_categories,
        sector_profile_used=ml_meta["sector_profile"],
        is_low_quality_warning=low_quality or bool(insufficient_categories),
        category_scores=category_scores,
        section_diffs=section_diffs,
        model_comparison=model_comparison,
        summary=summary,
        flags=flags,
        metrics=ratio_comparisons,
        line_items=line_items,
    )
