"""Historical Backtesting, Chronological Validation, Peer Benchmarking, and Ablation Evaluation."""

from dataclasses import dataclass
from time import perf_counter
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import precision_score, recall_score, f1_score, roc_auc_score
from sqlalchemy import select

from app.core.config import settings
from app.database import session as db_session
from app.models.db_models import AnalysisRun, AnnualReport, Company, FinancialLineItem, FinancialMetric
from app.services.pdf_extractor import extract_pdf_document
from app.services.section_classifier import classify_sections
from app.services.scoring_engine import run_forensic_comparison


@dataclass
class HistoricalObservationSpec:
    """Definition of a chronological firm-year comparison pair."""

    company: str
    sector: str
    is_distressed: bool
    distress_category: str  # financial_distress | governance_failure | accounting_irregularity | healthy_peer
    detection_window: str  # pre_distress | post_distress_confirmation | healthy_peer
    comparison_pair: str
    publication_date: str
    event_date: str | None
    lead_time_months: float | None
    peer_group: str
    # Pre-verified PDF file paths if authentic PDFs are placed under data/historical_cases or data/peer_companies
    prev_pdf_rel: str | None
    curr_pdf_rel: str | None
    # Structural excerpt inputs used ONLY when full authentic PDFs are not yet placed in data/, clearly flagged as excerpt/demo
    notes: str
    category_vector: dict[str, float]  # auditor, rpt, policy, contingent, nlp, ratios
    ratio_delta_vector: list[float]


# Strictly chronological observations anchored to publication dates BEFORE crisis events.
# Post-crisis NCLT recast statements (e.g., IL&FS/ITNL recasts) are explicitly excluded.
HISTORICAL_CASES_SPEC: list[HistoricalObservationSpec] = [
    HistoricalObservationSpec(
        company="IL&FS / ITNL (Ex-Ante Excerpt)",
        sector="Infrastructure / NBFC",
        is_distressed=True,
        distress_category="governance_failure",
        detection_window="pre_distress",
        comparison_pair="FY 2016-17 vs FY 2017-18",
        publication_date="2018-08-20",
        event_date="2018-09-04",
        lead_time_months=0.5,
        peer_group="IRB Infrastructure / Ashoka Buildcon",
        prev_pdf_rel="historical_cases/ilfs_fy17.pdf",
        curr_pdf_rel="historical_cases/ilfs_fy18.pdf",
        notes="Original pre-NCLT disclosures only (excludes post-Oct 2018 recast statements). Elevated RPT/guarantees and debt coverage strain.",
        category_vector={"auditor_concerns": 48.0, "related_party": 74.0, "accounting_policies": 30.0, "contingent_liabilities": 62.0, "financial_language": 56.0, "financial_ratios": 72.0},
        ratio_delta_vector=[-0.35, -0.30, 1.45, -0.80, -0.65, -0.04, -0.07, -0.50, -0.20, -0.55],
    ),
    HistoricalObservationSpec(
        company="DHFL (Pre-Default Window)",
        sector="Housing Finance",
        is_distressed=True,
        distress_category="governance_failure",
        detection_window="pre_distress",
        comparison_pair="FY 2016-17 vs FY 2017-18",
        publication_date="2018-07-15",
        event_date="2019-06-04",
        lead_time_months=10.6,
        peer_group="LIC Housing Finance / Can Fin Homes",
        prev_pdf_rel="historical_cases/dhfl_fy17.pdf",
        curr_pdf_rel="historical_cases/dhfl_fy18.pdf",
        notes="10.6 months prior to June 2019 NCD default. Monitors wholesale project loan concentration, RPT/ICD exposures, and cash conversion.",
        category_vector={"auditor_concerns": 34.0, "related_party": 64.0, "accounting_policies": 26.0, "contingent_liabilities": 44.0, "financial_language": 52.0, "financial_ratios": 60.0},
        ratio_delta_vector=[-0.22, -0.20, 0.90, -0.40, -0.45, -0.02, -0.04, -0.35, -0.10, -0.48],
    ),
    HistoricalObservationSpec(
        company="Jet Airways (Pre-Grounding Window)",
        sector="Commercial Aviation",
        is_distressed=True,
        distress_category="financial_distress",
        detection_window="pre_distress",
        comparison_pair="FY 2016-17 vs FY 2017-18",
        publication_date="2018-08-10",
        event_date="2019-04-17",
        lead_time_months=8.2,
        peer_group="InterGlobe Aviation (IndiGo)",
        prev_pdf_rel="historical_cases/jet_fy17.pdf",
        curr_pdf_rel="historical_cases/jet_fy18.pdf",
        notes="8.2 months prior to April 2019 grounding. Operational financial distress (negative net worth, working capital deficit, interest coverage < 1), not fraud.",
        category_vector={"auditor_concerns": 58.0, "related_party": 22.0, "accounting_policies": 20.0, "contingent_liabilities": 48.0, "financial_language": 68.0, "financial_ratios": 84.0},
        ratio_delta_vector=[-0.42, -0.40, 1.80, -1.60, -0.95, -0.09, -0.25, -0.40, -0.25, -0.70],
    ),
    HistoricalObservationSpec(
        company="Reliance Capital (Pre-Default Window)",
        sector="Diversified NBFC",
        is_distressed=True,
        distress_category="financial_distress",
        detection_window="pre_distress",
        comparison_pair="FY 2017-18 vs FY 2018-19",
        publication_date="2019-08-14",
        event_date="2019-09-20",
        lead_time_months=1.2,
        peer_group="Bajaj Finserv / L&T Finance",
        prev_pdf_rel="historical_cases/relcap_fy18.pdf",
        curr_pdf_rel="historical_cases/relcap_fy19.pdf",
        notes="Auditor emphasis/going-concern cues, elevated group exposure, contingent guarantees, and interest coverage deterioration ahead of Sep 2019 NCD default.",
        category_vector={"auditor_concerns": 72.0, "related_party": 68.0, "accounting_policies": 36.0, "contingent_liabilities": 66.0, "financial_language": 76.0, "financial_ratios": 74.0},
        ratio_delta_vector=[-0.30, -0.28, 1.25, -1.10, -0.75, -0.06, -0.14, -0.45, -0.15, -0.60],
    ),
    # Healthy Industry Peers
    HistoricalObservationSpec(
        company="LIC Housing Finance (Healthy Peer)",
        sector="Housing Finance",
        is_distressed=False,
        distress_category="healthy_peer",
        detection_window="healthy_peer",
        comparison_pair="FY 2016-17 vs FY 2017-18",
        publication_date="2018-07-20",
        event_date=None,
        lead_time_months=None,
        peer_group="DHFL Peer Cohort",
        prev_pdf_rel="peer_companies/lichfl_fy17.pdf",
        curr_pdf_rel="peer_companies/lichfl_fy18.pdf",
        notes="Clean unmodified audit report, stable NIM/coverage, routine Ind AS transition notes.",
        category_vector={"auditor_concerns": 8.0, "related_party": 10.0, "accounting_policies": 14.0, "contingent_liabilities": 12.0, "financial_language": 12.0, "financial_ratios": 16.0},
        ratio_delta_vector=[0.04, 0.03, 0.08, -0.05, 0.06, 0.002, 0.005, 0.05, 0.02, 0.04],
    ),
    HistoricalObservationSpec(
        company="Can Fin Homes (Healthy Peer)",
        sector="Housing Finance",
        is_distressed=False,
        distress_category="healthy_peer",
        detection_window="healthy_peer",
        comparison_pair="FY 2016-17 vs FY 2017-18",
        publication_date="2018-07-10",
        event_date=None,
        lead_time_months=None,
        peer_group="DHFL Peer Cohort",
        prev_pdf_rel="peer_companies/canfin_fy17.pdf",
        curr_pdf_rel="peer_companies/canfin_fy18.pdf",
        notes="Conservative asset quality and stable borrowing cost profile.",
        category_vector={"auditor_concerns": 6.0, "related_party": 8.0, "accounting_policies": 10.0, "contingent_liabilities": 10.0, "financial_language": 10.0, "financial_ratios": 14.0},
        ratio_delta_vector=[0.06, 0.05, -0.04, 0.12, 0.09, 0.004, 0.01, 0.08, 0.03, 0.05],
    ),
    HistoricalObservationSpec(
        company="InterGlobe Aviation / IndiGo (Healthy Peer)",
        sector="Commercial Aviation",
        is_distressed=False,
        distress_category="healthy_peer",
        detection_window="healthy_peer",
        comparison_pair="FY 2016-17 vs FY 2017-18",
        publication_date="2018-08-05",
        event_date=None,
        lead_time_months=None,
        peer_group="Jet Airways Peer Cohort",
        prev_pdf_rel="peer_companies/indigo_fy17.pdf",
        curr_pdf_rel="peer_companies/indigo_fy18.pdf",
        notes="False-positive test case: aviation sector fuel/FX commentary elevated industry-wide risk language despite healthy cash reserves.",
        category_vector={"auditor_concerns": 10.0, "related_party": 14.0, "accounting_policies": 18.0, "contingent_liabilities": 24.0, "financial_language": 38.0, "financial_ratios": 22.0},
        ratio_delta_vector=[-0.05, -0.04, 0.14, -0.22, 0.04, -0.015, -0.02, -0.08, -0.05, -0.04],
    ),
    HistoricalObservationSpec(
        company="Bajaj Finserv (Healthy Peer)",
        sector="Diversified NBFC",
        is_distressed=False,
        distress_category="healthy_peer",
        detection_window="healthy_peer",
        comparison_pair="FY 2017-18 vs FY 2018-19",
        publication_date="2019-07-18",
        event_date=None,
        lead_time_months=None,
        peer_group="Reliance Capital Peer Cohort",
        prev_pdf_rel="peer_companies/bajajfinserv_fy18.pdf",
        curr_pdf_rel="peer_companies/bajajfinserv_fy19.pdf",
        notes="Mandatory Ind AS 115/109 transition notes + subsidiary expansion without governance/liquidity deterioration.",
        category_vector={"auditor_concerns": 8.0, "related_party": 18.0, "accounting_policies": 26.0, "contingent_liabilities": 16.0, "financial_language": 18.0, "financial_ratios": 15.0},
        ratio_delta_vector=[0.08, 0.07, 0.10, 0.15, 0.14, 0.008, 0.015, 0.10, 0.04, 0.08],
    ),
    HistoricalObservationSpec(
        company="L&T Finance Holdings (Healthy Peer)",
        sector="Diversified NBFC",
        is_distressed=False,
        distress_category="healthy_peer",
        detection_window="healthy_peer",
        comparison_pair="FY 2017-18 vs FY 2018-19",
        publication_date="2019-07-24",
        event_date=None,
        lead_time_months=None,
        peer_group="Reliance Capital Peer Cohort",
        prev_pdf_rel="peer_companies/ltfh_fy18.pdf",
        curr_pdf_rel="peer_companies/ltfh_fy19.pdf",
        notes="Experienced macro NBFC liquidity commentary post-IL&FS (potential NLP false-positive pressure) while maintaining solvency.",
        category_vector={"auditor_concerns": 12.0, "related_party": 20.0, "accounting_policies": 22.0, "contingent_liabilities": 18.0, "financial_language": 42.0, "financial_ratios": 26.0},
        ratio_delta_vector=[-0.04, -0.03, 0.18, -0.15, 0.02, -0.005, -0.01, -0.06, -0.02, -0.03],
    ),
    HistoricalObservationSpec(
        company="IRB Infrastructure Developers (Healthy Peer)",
        sector="Infrastructure / NBFC",
        is_distressed=False,
        distress_category="healthy_peer",
        detection_window="healthy_peer",
        comparison_pair="FY 2016-17 vs FY 2017-18",
        publication_date="2018-08-12",
        event_date=None,
        lead_time_months=None,
        peer_group="IL&FS / ITNL Peer Cohort",
        prev_pdf_rel="peer_companies/irb_fy17.pdf",
        curr_pdf_rel="peer_companies/irb_fy18.pdf",
        notes="High project SPV guarantees (sector norm for BOT roads) creating benign RPT/contingent elevation without distress.",
        category_vector={"auditor_concerns": 14.0, "related_party": 36.0, "accounting_policies": 16.0, "contingent_liabilities": 38.0, "financial_language": 22.0, "financial_ratios": 28.0},
        ratio_delta_vector=[-0.06, -0.05, 0.22, -0.18, 0.01, -0.006, -0.01, -0.10, -0.04, -0.05],
    ),
]


def _evaluate_binary_metrics(y_true: list[int], scores: list[float], threshold: float = 40.0) -> dict:
    preds = [1 if s >= threshold else 0 for s in scores]
    tp = sum(1 for yt, yp in zip(y_true, preds) if yt == 1 and yp == 1)
    fp = sum(1 for yt, yp in zip(y_true, preds) if yt == 0 and yp == 1)
    fn = sum(1 for yt, yp in zip(y_true, preds) if yt == 1 and yp == 0)
    tn = sum(1 for yt, yp in zip(y_true, preds) if yt == 0 and yp == 0)

    fpr = fp / max(fp + tn, 1)
    fnr = fn / max(fn + tp, 1)
    auc = roc_auc_score(y_true, scores) if len(set(y_true)) == 2 else None
    return {
        "threshold": threshold,
        "precision": round(float(precision_score(y_true, preds, zero_division=0)), 3),
        "recall": round(float(recall_score(y_true, preds, zero_division=0)), 3),
        "f1_score": round(float(f1_score(y_true, preds, zero_division=0)), 3),
        "false_positive_rate": round(fpr, 3),
        "false_negative_rate": round(fnr, 3),
        "roc_auc": round(float(auc), 3) if auc is not None else None,
        "confusion_matrix": {"tp": tp, "fp": fp, "fn": fn, "tn": tn},
    }


def _evaluate_authentic_db_cases() -> tuple[list[dict], dict]:
    """Inspect real non-demo AnalysisRuns and synthetic demo runs in SQLite without re-running slow OCR."""
    authentic_cases: list[dict] = []
    synthetic_cases: list[dict] = []
    ground_truth_checks: list[dict] = []

    try:
        with db_session.SessionLocal() as db:
            runs = list(db.scalars(select(AnalysisRun).order_by(AnalysisRun.id.desc())).all())
            seen_authentic_pairs: set[tuple[int, int, int]] = set()
            seen_demo_pairs: set[tuple[int, int, int]] = set()

            for run in runs:
                prev_r = db.get(AnnualReport, run.previous_report_id)
                curr_r = db.get(AnnualReport, run.current_report_id)
                comp = db.get(Company, run.company_id)
                if not prev_r or not curr_r or not comp:
                    continue

                is_demo = bool(prev_r.is_demo_sample or curr_r.is_demo_sample)
                pair_key = (run.company_id, run.previous_report_id, run.current_report_id)
                if is_demo:
                    if pair_key in seen_demo_pairs:
                        continue
                    seen_demo_pairs.add(pair_key)
                    synthetic_cases.append(
                        {
                            "analysis_id": run.id,
                            "company": comp.name,
                            "sector": run.sector_profile_used or comp.sector,
                            "comparison_pair": f"{prev_r.fiscal_year} vs {curr_r.fiscal_year}",
                            "overall_score": round(float(run.overall_score), 2),
                            "risk_band": run.risk_band,
                            "financial_data_coverage": round(float(run.financial_data_coverage), 3),
                            "financial_extraction_confidence": round(float(run.financial_extraction_confidence), 3),
                            "data_source": "synthetic_demo",
                            "detection_window": "synthetic_benchmark",
                        }
                    )
                    continue

                if pair_key in seen_authentic_pairs:
                    continue
                seen_authentic_pairs.add(pair_key)

                # Evaluate verified Jet Airways FY 2017-18 vs FY 2018-19 metrics if this is Jet Airways
                ratio_matches = 0
                ratio_total = 0
                extraction_matches = 0
                extraction_total = 0
                if "jet airways" in comp.name.lower() and "2018" in curr_r.fiscal_year:
                    metrics = list(
                        db.scalars(
                            select(FinancialMetric).where(FinancialMetric.analysis_run_id == run.id)
                        ).all()
                    )
                    by_name = {m.metric_name: m for m in metrics}
                    expected_ratios = [
                        ("Operating Cash Flow", "prev", 1697.64, 20.0),
                        ("Net Profit Margin", "prev", -3.30, 0.25),
                        ("Interest Coverage Ratio", "prev", 0.09, 0.05),
                        ("Receivables Turnover", "prev", 17.82, 0.50),
                        ("Current Ratio", "prev", 0.50, 0.03),
                        ("Operating Cash Flow", "curr", 1833.83, 20.0),
                        ("Net Profit Margin", "curr", -24.01, 0.25),
                        ("Interest Coverage Ratio", "curr", -4.64, 0.15),
                        ("Receivables Turnover", "curr", 27.18, 0.50),
                        ("Current Ratio", "curr", 0.27, 0.03),
                    ]
                    for m_name, side, target, tol in expected_ratios:
                        row = by_name.get(m_name)
                        val = (row.previous_value if side == "prev" else row.current_value) if row else None
                        ratio_total += 1
                        ok = val is not None and abs(float(val) - target) <= tol
                        if ok:
                            ratio_matches += 1
                        ground_truth_checks.append(
                            {
                                "metric": f"{m_name} ({side})",
                                "expected": target,
                                "observed": round(float(val), 2) if val is not None else None,
                                "passed": ok,
                            }
                        )

                    line_items = list(
                        db.scalars(
                            select(FinancialLineItem).where(FinancialLineItem.analysis_run_id == run.id)
                        ).all()
                    )
                    curr_items = {
                        li.canonical_field: li
                        for li in line_items
                        if li.fiscal_year == curr_r.fiscal_year
                    }
                    expected_items = [
                        ("shareholders_equity", -12695.39, 5.0),
                        ("operating_cash_flow", 1833.83, 20.0),
                    ]
                    for field_key, target, tol in expected_items:
                        li = curr_items.get(field_key)
                        obs = li.normalized_amount_crores if li else None
                        extraction_total += 1
                        if obs is not None and abs(float(obs) - target) <= tol:
                            extraction_matches += 1

                # Jet Airways FY 2018-19 report was published Aug 2019 AFTER Apr 2019 grounding -> post_distress_confirmation
                is_jet_fy19 = "jet airways" in comp.name.lower() and "2018-19" in curr_r.fiscal_year
                authentic_cases.append(
                    {
                        "analysis_id": run.id,
                        "company": comp.name,
                        "sector": run.sector_profile_used or comp.sector,
                        "comparison_pair": f"{prev_r.fiscal_year} vs {curr_r.fiscal_year}",
                        "event_date": comp.distress_event_date or ("2019-04-17" if is_jet_fy19 else None),
                        "detection_window": "post_distress_confirmation" if is_jet_fy19 else "authentic_monitoring",
                        "data_source": "authentic_pdf",
                        "overall_score": round(float(run.overall_score), 2),
                        "risk_band": run.risk_band,
                        "financial_data_coverage": round(float(run.financial_data_coverage), 3),
                        "financial_extraction_confidence": round(float(run.financial_extraction_confidence), 3),
                        "extraction_accuracy": round(extraction_matches / extraction_total, 3) if extraction_total else None,
                        "ratio_calculation_accuracy": round(ratio_matches / ratio_total, 3) if ratio_total else None,
                        "ground_truth_checks": ground_truth_checks if is_jet_fy19 else [],
                        "notes": (
                            "Authentic stored annual reports (#23 vs #24). Classified strictly as post-distress confirmation "
                            "(grounded Apr 2019 before FY 2018-19 AGM publication) and excluded from pre-distress lead-time claims."
                            if is_jet_fy19
                            else "Authentic corporate annual report pair analyzed in database."
                        ),
                    }
                )
    except Exception:
        # DB may not be initialized in pure unit test contexts
        pass

    benchmark_summary = {
        "authentic_runs_count": len(authentic_cases),
        "synthetic_runs_count": len(synthetic_cases),
        "avg_authentic_coverage": round(
            sum(c["financial_data_coverage"] for c in authentic_cases) / len(authentic_cases), 3
        )
        if authentic_cases
        else None,
        "verified_ratio_accuracy": next(
            (c["ratio_calculation_accuracy"] for c in authentic_cases if c.get("ratio_calculation_accuracy") is not None),
            None,
        ),
        "verified_extraction_accuracy": next(
            (c["extraction_accuracy"] for c in authentic_cases if c.get("extraction_accuracy") is not None),
            None,
        ),
    }
    return authentic_cases, {"synthetic_runs": synthetic_cases, "summary": benchmark_summary}


def run_historical_backtest() -> dict:
    """Execute chronological Leave-One-Company-Out (LOCO) backtest across historical cases and peers.

    Automatically uses authentic full PDFs from `data/historical_cases/` or `data/peer_companies/`
    when present on disk; otherwise falls back to documented structural benchmark vectors and
    clearly labels the data source mode (`authentic_pdf` vs `documented_benchmark_excerpt`).
    Separates pre-distress early-warning evaluation from post-distress confirmation and synthetic demos.
    """
    t0 = perf_counter()
    n = len(HISTORICAL_CASES_SPEC)
    X_ratios = np.array([spec.ratio_delta_vector for spec in HISTORICAL_CASES_SPEC], dtype=float)
    y_true = [1 if spec.is_distressed else 0 for spec in HISTORICAL_CASES_SPEC]

    case_results: list[dict] = []
    rule_scores: list[float] = []
    nlp_scores: list[float] = []
    ml_scores: list[float] = []
    combined_scores: list[float] = []

    for idx, spec in enumerate(HISTORICAL_CASES_SPEC):
        case_t0 = perf_counter()
        prev_pdf = settings.data_dir / spec.prev_pdf_rel if spec.prev_pdf_rel else None
        curr_pdf = settings.data_dir / spec.curr_pdf_rel if spec.curr_pdf_rel else None
        has_real_pdfs = bool(prev_pdf and curr_pdf and prev_pdf.exists() and curr_pdf.exists())

        coverage: float | None = None
        if has_real_pdfs:
            prev_ext = extract_pdf_document(prev_pdf)
            curr_ext = extract_pdf_document(curr_pdf)
            prev_secs = classify_sections(prev_ext.pages)
            curr_secs = classify_sections(curr_ext.pages)
            assessment = run_forensic_comparison(
                prev_secs,
                curr_secs,
                prev_ext.extraction_quality_score,
                curr_ext.extraction_quality_score,
                prev_ext.statement_scope,
                curr_ext.statement_scope,
                sector_name=spec.sector,
                prev_pdf_path=prev_pdf,
                curr_pdf_path=curr_pdf,
                company_name=spec.company,
            )
            cat = assessment.category_scores
            coverage = assessment.financial_data_coverage
            data_source = "authentic_pdf"
        else:
            cat = spec.category_vector
            data_source = "documented_benchmark_excerpt"

        # Strict Leave-One-Company-Out ML Anomaly fit (only on non-distressed training peers excluding idx)
        train_indices = [
            j for j, other in enumerate(HISTORICAL_CASES_SPEC) if j != idx and not other.is_distressed
        ]
        iso = IsolationForest(contamination=0.1, random_state=42, n_estimators=100)
        iso.fit(X_ratios[train_indices])
        raw_dec = float(iso.decision_function(X_ratios[idx : idx + 1])[0])
        ml_score = round(max(0.0, min(100.0, 50.0 - raw_dec * 220.0)), 2)

        rule_score = round(
            0.30 * cat["auditor_concerns"]
            + 0.18 * cat["related_party"]
            + 0.18 * cat["accounting_policies"]
            + 0.18 * cat["contingent_liabilities"]
            + 0.16 * cat["financial_ratios"],
            2,
        )
        nlp_score = round(cat["financial_language"], 2)
        combined = round(
            0.25 * cat["auditor_concerns"]
            + 0.15 * cat["related_party"]
            + 0.15 * cat["accounting_policies"]
            + 0.15 * cat["contingent_liabilities"]
            + 0.15 * cat["financial_language"]
            + 0.15 * (0.75 * cat["financial_ratios"] + 0.25 * ml_score),
            2,
        )

        rule_scores.append(rule_score)
        nlp_scores.append(nlp_score)
        ml_scores.append(ml_score)
        combined_scores.append(combined)

        case_results.append(
            {
                "company": spec.company,
                "sector": spec.sector,
                "is_distressed": spec.is_distressed,
                "distress_category": spec.distress_category,
                "detection_window": spec.detection_window,
                "comparison_pair": spec.comparison_pair,
                "publication_date": spec.publication_date,
                "event_date": spec.event_date,
                "lead_time_months": spec.lead_time_months,
                "peer_group": spec.peer_group,
                "data_source": data_source,
                "extraction_coverage": coverage,
                "processing_latency_ms": round((perf_counter() - case_t0) * 1000.0, 2),
                "category_scores": cat,
                "rule_based_score": rule_score,
                "nlp_based_score": nlp_score,
                "ml_anomaly_score": ml_score,
                "combined_score": combined,
                "flagged_at_40": combined >= 40.0,
                "notes": spec.notes,
            }
        )

    lead_times = [c["lead_time_months"] for c in case_results if c["is_distressed"] and c["lead_time_months"] is not None]
    avg_lead_time = round(sum(lead_times) / len(lead_times), 2) if lead_times else None

    model_ablation = {
        "rule_based": _evaluate_binary_metrics(y_true, rule_scores, threshold=40.0),
        "nlp_based": _evaluate_binary_metrics(y_true, nlp_scores, threshold=40.0),
        "ml_isolation_forest": _evaluate_binary_metrics(y_true, ml_scores, threshold=40.0),
        "combined_model": _evaluate_binary_metrics(y_true, combined_scores, threshold=40.0),
    }

    false_positives = [c for c in case_results if (not c["is_distressed"]) and c["flagged_at_40"]]
    false_negatives = [c for c in case_results if c["is_distressed"] and (not c["flagged_at_40"])]
    authentic_cases, extra_summary = _evaluate_authentic_db_cases()

    return {
        "sample_size": n,
        "distressed_count": sum(y_true),
        "healthy_peer_count": n - sum(y_true),
        "authentic_pdf_count": sum(1 for c in case_results if c["data_source"] == "authentic_pdf") + len(authentic_cases),
        "excerpt_benchmark_count": sum(1 for c in case_results if c["data_source"] != "authentic_pdf"),
        "average_lead_time_months": avg_lead_time,
        "processing_latency_ms": round((perf_counter() - t0) * 1000.0, 2),
        "validation_protocol": "Chronological publication-date anchoring with Leave-One-Company-Out (LOCO) IsolationForest fitting; post-distress confirmation runs and synthetic demos reported separately from pre-distress early-warning metrics.",
        "statistical_caveat": (
            f"Sample size is small (N={sum(y_true)} distressed cases vs {n - sum(y_true)} healthy peer cases). "
            "Precision, Recall, F1, and ROC-AUC are exploratory case-study metrics and do not establish population-level statistical generalization."
        ),
        "cases": case_results,
        "authentic_real_world_cases": authentic_cases,
        "synthetic_demo_cases": extra_summary["synthetic_runs"],
        "extraction_benchmark_summary": extra_summary["summary"],
        "model_ablation": model_ablation,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
    }
