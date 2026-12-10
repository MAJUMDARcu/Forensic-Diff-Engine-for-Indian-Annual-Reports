"""Module F: Provenance-backed, sector-aware Financial Ratio & Anomaly Analyzer."""

from dataclasses import dataclass, field
from pathlib import Path
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from app.services.financial_extractor import (
    ExtractedLineItem,
    StatementExtractionBundle,
    extract_structured_financials_from_pdf,
    extract_structured_financials_from_sections,
    build_page_text_hints,
)
from app.services.sector_profiles import SectorProfile, resolve_sector_profile
from app.services.section_classifier import IdentifiedSection


@dataclass
class RatioComparison:
    """Single ratio value across prior and current years with explicit status and provenance."""

    metric_name: str
    previous_value: float | None
    current_value: float | None
    abs_change: float | None
    pct_change: float | None
    unit: str
    status: str  # improved | deteriorated | stable | missing_data | extraction_failed | insufficient_confidence | not_applicable
    status_reason: str
    formula_description: str
    previous_confidence: float
    current_confidence: float
    provenance_json: dict
    is_deterioration: bool
    explanation: str


@dataclass
class RatioSignal:
    """Forensic flag generated from material financial deterioration or negative net worth."""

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


_HEALTHY_YOY_BASELINE = np.array(
    [
        [0.05, 0.04, -0.05, 0.2, 0.08, 0.005, 0.01, 0.1, 0.1, 0.05],
        [-0.04, -0.03, 0.06, -0.15, 0.03, -0.004, -0.008, -0.1, 0.05, -0.03],
        [0.10, 0.08, -0.10, 0.35, 0.12, 0.01, 0.015, 0.2, 0.15, 0.08],
        [-0.08, -0.06, 0.12, -0.25, -0.02, -0.008, -0.012, -0.15, -0.1, -0.06],
        [0.02, 0.01, 0.02, 0.05, 0.05, 0.002, 0.003, 0.05, 0.02, 0.02],
        [0.07, 0.06, -0.04, 0.18, 0.10, 0.007, 0.01, 0.12, 0.08, 0.06],
        [-0.02, -0.02, 0.05, -0.10, 0.01, -0.003, -0.005, -0.05, -0.04, -0.02],
        [0.00, 0.00, 0.00, 0.00, 0.04, 0.001, 0.001, 0.00, 0.00, 0.01],
    ]
)


def compute_isolation_forest_anomaly(
    delta_vector: list[float],
    training_matrix: np.ndarray | None = None,
    valid_feature_count: int | None = None,
) -> tuple[float, bool, bool]:
    """Score a YoY ratio delta vector using StandardScaler + IsolationForest strictly when >=5 valid ratios exist.

    Returns `(anomaly_score, is_outlier, ml_available)`. Never fabricates ML anomaly scores on sparse vectors.
    """
    if valid_feature_count is not None and valid_feature_count < 5:
        return 0.0, False, False
    train_x = training_matrix if training_matrix is not None and len(training_matrix) >= 6 else _HEALTHY_YOY_BASELINE
    scaler = StandardScaler()
    scaled_train = scaler.fit_transform(train_x)
    clipped_sample = np.clip(np.array([delta_vector], dtype=float), -5.0, 5.0)
    scaled_sample = scaler.transform(clipped_sample)

    model = IsolationForest(contamination=0.1, random_state=42, n_estimators=100)
    model.fit(scaled_train)
    raw_decision = float(model.decision_function(scaled_sample)[0])
    pred = int(model.predict(scaled_sample)[0])
    norm = max(0.0, min(100.0, 50.0 - raw_decision * 180.0))
    return round(norm, 2), pred == -1, True


def _item_prov(item: ExtractedLineItem | None) -> dict | None:
    if item is None:
        return None
    return {
        "field": item.canonical_field,
        "label": item.original_label,
        "original_amount": item.original_amount,
        "original_unit": item.original_unit,
        "normalized_crores": item.normalized_amount_crores,
        "page": item.pdf_page_number,
        "row": item.table_row_index,
        "col": item.table_col_index,
        "column_header": item.column_header,
        "statement": item.statement_type,
        "basis": item.reporting_basis,
        "method": item.extraction_method,
        "confidence": item.extraction_confidence,
        "raw_text": getattr(item, "raw_ocr_text", ""),
        "bbox": getattr(item, "bbox_json", None),
        "alternative_candidates": getattr(item, "alternative_candidates_json", []),
        "validation_checks": getattr(item, "validation_checks_json", []),
    }


def _compute_single_year_ratio(
    metric_name: str,
    bundle: StatementExtractionBundle,
    sector: SectorProfile,
) -> tuple[float | None, str, str, float, list[dict], str]:
    """Compute one ratio for a single year with strict edge-case guards and provenance.

    Returns (value, status_if_unusable, status_reason, confidence, input_provenances, formula_desc).
    """
    items = bundle.items
    comp = bundle.comparative_values_crores

    def _get(k: str) -> ExtractedLineItem | None:
        return items.get(k)

    def _min_conf(reqs: list[ExtractedLineItem | None]) -> float:
        valid = [r.extraction_confidence for r in reqs if r is not None]
        return round(min(valid), 3) if valid else 0.0

    def _provs(reqs: list[ExtractedLineItem | None]) -> list[dict]:
        return [p for r in reqs if (p := _item_prov(r)) is not None]

    if metric_name == "Current Ratio":
        formula = "Total Current Assets / Total Current Liabilities"
        if not sector.current_ratios_applicable:
            return None, "not_applicable", f"Not applicable for {sector.display_name}.", 1.0, [], formula
        ca, cl = _get("current_assets"), _get("current_liabilities")
        if (ca and ca.extraction_confidence < 0.60) or (cl and cl.extraction_confidence < 0.60):
            conf = _min_conf([ca, cl])
            return None, "insufficient_confidence", f"Low extraction or arithmetic-check confidence ({conf:.2f}).", conf, _provs([ca, cl]), formula
        if not ca or not cl:
            return None, "missing_data", "Missing Total Current Assets or Total Current Liabilities.", _min_conf([ca, cl]), _provs([ca, cl]), formula
        conf = _min_conf([ca, cl])
        if cl.normalized_amount_crores <= 0:
            return None, "not_applicable", "Total Current Liabilities <= 0.", conf, _provs([ca, cl]), formula
        return round(ca.normalized_amount_crores / cl.normalized_amount_crores, 2), "ok", "", conf, _provs([ca, cl]), formula

    if metric_name == "Quick Ratio":
        formula = "(Total Current Assets - Inventories) / Total Current Liabilities"
        if not sector.current_ratios_applicable:
            return None, "not_applicable", f"Not applicable for {sector.display_name}.", 1.0, [], formula
        ca, inv, cl = _get("current_assets"), _get("inventory"), _get("current_liabilities")
        if (ca and ca.extraction_confidence < 0.60) or (cl and cl.extraction_confidence < 0.60) or (inv and inv.extraction_confidence < 0.60):
            conf = _min_conf([ca, inv, cl])
            return None, "insufficient_confidence", f"Low extraction or arithmetic-check confidence ({conf:.2f}).", conf, _provs([ca, inv, cl]), formula
        if not ca or not cl or (inv is None and sector.inventory_turnover_applicable):
            return None, "missing_data", "Missing Current Assets, Inventories, or Current Liabilities.", _min_conf([ca, inv, cl]), _provs([ca, inv, cl]), formula
        if inv is None:
            # For non-inventory service/NBFC firms without Inventory line, treat inventory as 0 only if explicitly absent
            inv_val = 0.0
            reqs = [ca, cl]
            formula = "Total Current Assets / Total Current Liabilities (no Inventory reported)"
        else:
            inv_val = inv.normalized_amount_crores
            reqs = [ca, inv, cl]
        conf = _min_conf(reqs)
        if conf < 0.60:
            return None, "insufficient_confidence", f"Low extraction confidence ({conf:.2f}).", conf, _provs(reqs), formula
        if cl.normalized_amount_crores <= 0:
            return None, "not_applicable", "Total Current Liabilities <= 0.", conf, _provs(reqs), formula
        return round((ca.normalized_amount_crores - inv_val) / cl.normalized_amount_crores, 2), "ok", "", conf, _provs(reqs), formula

    if metric_name == "Debt-to-Equity Ratio":
        formula = "Total Debt (Borrowings + Current Maturities) / Total Equity"
        if sector.debt_to_equity_elevated_min is None:
            return None, "not_applicable", f"Not applicable for {sector.display_name}.", 1.0, [], formula
        debt, eq = _get("total_debt"), _get("shareholders_equity")
        if not debt or not eq:
            return None, "missing_data", "Missing Total Borrowings or Total Equity.", _min_conf([debt, eq]), _provs([debt, eq]), formula
        conf = _min_conf([debt, eq])
        if conf < 0.60:
            return None, "insufficient_confidence", f"Low extraction confidence ({conf:.2f}).", conf, _provs([debt, eq]), formula
        if eq.normalized_amount_crores <= 0:
            return (
                None,
                "not_applicable",
                f"Negative/zero Shareholders' Equity ({eq.normalized_amount_crores:,.2f} Cr); Debt-to-Equity ratio is undefined and signals capital erosion.",
                conf,
                _provs([debt, eq]),
                formula,
            )
        return round(debt.normalized_amount_crores / eq.normalized_amount_crores, 2), "ok", "", conf, _provs([debt, eq]), formula

    if metric_name == "Interest Coverage Ratio":
        formula = "EBIT (Profit Before Tax + Finance Costs) / Finance Costs"
        ebit_item = _get("ebit")
        pbt_item = _get("profit_before_tax")
        fin_item = _get("interest_expense")
        if not fin_item or (not ebit_item and not pbt_item):
            return None, "missing_data", "Missing Finance Costs or Profit Before Tax / EBIT.", _min_conf([ebit_item, pbt_item, fin_item]), _provs([ebit_item, pbt_item, fin_item]), formula
        reqs = [ebit_item or pbt_item, fin_item]
        conf = _min_conf(reqs)
        if conf < 0.60:
            return None, "insufficient_confidence", f"Low extraction confidence ({conf:.2f}).", conf, _provs(reqs), formula
        if fin_item.normalized_amount_crores <= 0.001:
            return None, "not_applicable", "Finance Costs are zero or near zero.", conf, _provs(reqs), formula
        ebit_val = ebit_item.normalized_amount_crores if ebit_item else (pbt_item.normalized_amount_crores + fin_item.normalized_amount_crores)  # type: ignore[union-attr]
        return round(ebit_val / fin_item.normalized_amount_crores, 2), "ok", "", conf, _provs(reqs), formula

    if metric_name == "Operating Cash Flow":
        formula = "Net Cash Flow Generated from / (Used in) Operating Activities (INR Crores)"
        ocf = _get("operating_cash_flow")
        if not ocf:
            return None, "missing_data", "Operating Cash Flow line item not extracted.", 0.0, [], formula
        if ocf.extraction_confidence < 0.60:
            return None, "insufficient_confidence", f"Low extraction confidence ({ocf.extraction_confidence:.2f}).", ocf.extraction_confidence, _provs([ocf]), formula
        return round(ocf.normalized_amount_crores, 2), "ok", "", ocf.extraction_confidence, _provs([ocf]), formula

    if metric_name == "Net Profit Margin":
        formula = "(Profit/(Loss) for the Year / Revenue from Operations) * 100"
        pat, rev = _get("net_profit"), _get("revenue")
        if not pat or not rev:
            return None, "missing_data", "Missing Profit/(Loss) for the Year or Revenue from Operations.", _min_conf([pat, rev]), _provs([pat, rev]), formula
        conf = _min_conf([pat, rev])
        if conf < 0.60:
            return None, "insufficient_confidence", f"Low extraction confidence ({conf:.2f}).", conf, _provs([pat, rev]), formula
        if rev.normalized_amount_crores <= 0.01:
            return None, "not_applicable", "Revenue from Operations is zero or near zero.", conf, _provs([pat, rev]), formula
        return round((pat.normalized_amount_crores / rev.normalized_amount_crores) * 100.0, 2), "ok", "", conf, _provs([pat, rev]), formula

    if metric_name == "Return on Equity":
        formula = "(Profit/(Loss) for the Year / Average Total Equity) * 100"
        pat, eq = _get("net_profit"), _get("shareholders_equity")
        if not pat or not eq:
            return None, "missing_data", "Missing Profit/(Loss) for the Year or Total Equity.", _min_conf([pat, eq]), _provs([pat, eq]), formula
        conf = _min_conf([pat, eq])
        if conf < 0.60:
            return None, "insufficient_confidence", f"Low extraction confidence ({conf:.2f}).", conf, _provs([pat, eq]), formula
        open_eq = comp.get("shareholders_equity")
        avg_eq = (open_eq + eq.normalized_amount_crores) / 2.0 if open_eq is not None else eq.normalized_amount_crores
        if open_eq is None:
            formula = "(Profit/(Loss) for the Year / Closing Total Equity) * 100 (opening equity unavailable)"
        if eq.normalized_amount_crores <= 0 or avg_eq <= 0:
            return (
                None,
                "not_applicable",
                f"Negative/zero Total Equity (closing {eq.normalized_amount_crores:,.2f} Cr); ROE is distorted and undefined.",
                conf,
                _provs([pat, eq]),
                formula,
            )
        return round((pat.normalized_amount_crores / avg_eq) * 100.0, 2), "ok", "", conf, _provs([pat, eq]), formula

    if metric_name == "Receivables Turnover":
        formula = "Revenue from Operations / Average Trade Receivables"
        rev, rec = _get("revenue"), _get("receivables")
        if not rev or not rec:
            return None, "missing_data", "Missing Revenue from Operations or Trade Receivables.", _min_conf([rev, rec]), _provs([rev, rec]), formula
        conf = _min_conf([rev, rec])
        if conf < 0.60:
            return None, "insufficient_confidence", f"Low extraction confidence ({conf:.2f}).", conf, _provs([rev, rec]), formula
        open_rec = comp.get("receivables")
        avg_rec = (open_rec + rec.normalized_amount_crores) / 2.0 if open_rec is not None else rec.normalized_amount_crores
        if open_rec is None:
            formula = "Revenue from Operations / Closing Trade Receivables (opening balance unavailable)"
        if avg_rec <= 0.01:
            return None, "not_applicable", "Average Trade Receivables are zero or near zero.", conf, _provs([rev, rec]), formula
        return round(rev.normalized_amount_crores / avg_rec, 2), "ok", "", conf, _provs([rev, rec]), formula

    if metric_name == "Inventory Turnover":
        formula = "Cost of Goods Sold / Average Inventory"
        cogs, inv = _get("cogs"), _get("inventory")
        if not sector.inventory_turnover_applicable and cogs is None:
            return (
                None,
                "not_applicable",
                f"Not applicable for {sector.display_name} when no COGS line item is disclosed on Ind AS P&L.",
                1.0,
                _provs([inv]),
                formula,
            )
        if not cogs or not inv:
            return None, "missing_data", "Missing Cost of Goods Sold or Inventories (never substitutes unrelated lines).", _min_conf([cogs, inv]), _provs([cogs, inv]), formula
        conf = _min_conf([cogs, inv])
        if conf < 0.60:
            return None, "insufficient_confidence", f"Low extraction confidence ({conf:.2f}).", conf, _provs([cogs, inv]), formula
        open_inv = comp.get("inventory")
        avg_inv = (open_inv + inv.normalized_amount_crores) / 2.0 if open_inv is not None else inv.normalized_amount_crores
        if avg_inv <= 0.01:
            return None, "not_applicable", "Average Inventory is zero or near zero.", conf, _provs([cogs, inv]), formula
        return round(cogs.normalized_amount_crores / avg_inv, 2), "ok", "", conf, _provs([cogs, inv]), formula

    if metric_name == "Operating Cash Flow to Net Profit Ratio":
        formula = "Operating Cash Flow / Profit/(Loss) for the Year"
        ocf, pat = _get("operating_cash_flow"), _get("net_profit")
        if not ocf or not pat:
            return None, "missing_data", "Missing Operating Cash Flow or Net Profit.", _min_conf([ocf, pat]), _provs([ocf, pat]), formula
        conf = _min_conf([ocf, pat])
        if conf < 0.60:
            return None, "insufficient_confidence", f"Low extraction confidence ({conf:.2f}).", conf, _provs([ocf, pat]), formula
        if pat.normalized_amount_crores <= 0.01:
            return (
                None,
                "not_applicable",
                f"Negative/zero Net Profit ({pat.normalized_amount_crores:,.2f} Cr); cash-conversion ratio is mathematically distorted under net losses.",
                conf,
                _provs([ocf, pat]),
                formula,
            )
        return round(ocf.normalized_amount_crores / pat.normalized_amount_crores, 2), "ok", "", conf, _provs([ocf, pat]), formula

    return None, "missing_data", "Unknown metric.", 0.0, [], ""


METRIC_SPECS: list[tuple[str, str, str, str, float]] = [
    ("Current Ratio", "x", "higher_better", "Measures short-term liquidity buffer against current obligations.", 16.0),
    ("Quick Ratio", "x", "higher_better", "Tests near-cash liquidity excluding inventories.", 14.0),
    ("Debt-to-Equity Ratio", "x", "lower_better", "Measures financial leverage relative to shareholders' equity.", 18.0),
    ("Interest Coverage Ratio", "x", "higher_better", "Tests operating earnings capacity (EBIT) to service finance costs.", 20.0),
    ("Operating Cash Flow", "INR Cr", "higher_better", "Tracks cash generated by core operations before financing/investing.", 18.0),
    ("Net Profit Margin", "%", "higher_better", "Tracks net profitability per unit of revenue from operations.", 14.0),
    ("Return on Equity", "%", "higher_better", "Measures return earned on average shareholders' equity.", 12.0),
    ("Receivables Turnover", "x", "higher_better", "Measures collection velocity; sharp drops can signal aggressive booking or overdue receivables.", 12.0),
    ("Inventory Turnover", "x", "higher_better", "Measures COGS-to-inventory efficiency in inventory-intensive industries.", 10.0),
    ("Operating Cash Flow to Net Profit Ratio", "x", "higher_better", "Measures accrual quality; <0.5x indicates paper profits not converting into cash.", 18.0),
]


def _choose_matching_basis(
    prev_pdf: Path | None,
    curr_pdf: Path | None,
    prev_hints: dict[int, str] | None = None,
    curr_hints: dict[int, str] | None = None,
) -> str | None:
    """Detect whether both PDFs share consolidated or standalone scope so comparisons never mix bases."""
    if not prev_pdf or not curr_pdf:
        return None
    import pymupdf as fitz
    from app.services.financial_extractor import _classify_statement_page

    def _bases(path: Path, hints: dict[int, str] | None) -> set[str]:
        doc = fitz.open(str(path))
        found: set[str] = set()
        try:
            for idx, p in enumerate(doc):
                txt = p.get_text("text") or ""
                if len(txt.strip()) < 40 and hints and (idx + 1) in hints:
                    txt = hints[idx + 1]
                st, bs = _classify_statement_page(txt)
                if st in {"balance_sheet", "profit_and_loss"} and bs in {"standalone", "consolidated"}:
                    found.add(bs)
        finally:
            doc.close()
        return found

    b1, b2 = _bases(prev_pdf, prev_hints), _bases(curr_pdf, curr_hints)
    both = b1 & b2
    if "consolidated" in both:
        return "consolidated"
    if "standalone" in both:
        return "standalone"
    return None


def analyze_financial_ratios(
    prev_sections: dict[str, IdentifiedSection],
    curr_sections: dict[str, IdentifiedSection],
    baseline_matrix: np.ndarray | None = None,
    prev_pdf_path: Path | None = None,
    curr_pdf_path: Path | None = None,
    company_name: str = "Company",
    prev_fiscal_year: str = "Previous FY",
    curr_fiscal_year: str = "Current FY",
    sector_name: str | None = None,
) -> tuple[float, list[RatioComparison], list[RatioSignal], dict]:
    """Compare all 10 financial ratios with provenance, sector calibration, and missing-data protection."""
    sector = resolve_sector_profile(sector_name)

    if prev_pdf_path and prev_pdf_path.exists() and curr_pdf_path and curr_pdf_path.exists():
        prev_hints = build_page_text_hints(prev_sections)
        curr_hints = build_page_text_hints(curr_sections)
        shared_basis = _choose_matching_basis(prev_pdf_path, curr_pdf_path, prev_hints, curr_hints)
        prev_bundle = extract_structured_financials_from_pdf(
            prev_pdf_path, company_name, prev_fiscal_year, preferred_basis=shared_basis, page_text_hints=prev_hints
        )
        curr_bundle = extract_structured_financials_from_pdf(
            curr_pdf_path, company_name, curr_fiscal_year, preferred_basis=shared_basis, page_text_hints=curr_hints
        )
    else:
        prev_bundle = extract_structured_financials_from_sections(prev_sections, company_name, prev_fiscal_year)
        curr_bundle = extract_structured_financials_from_sections(curr_sections, company_name, curr_fiscal_year)

    comparisons: list[RatioComparison] = []
    signals: list[RatioSignal] = []
    raw_score = 0.0
    delta_vector: list[float] = []

    applicable_count = 0
    populated_applicable_count = 0
    conf_samples: list[float] = []

    for metric_name, unit, direction, why, weight in METRIC_SPECS:
        pv, p_status, p_reason, p_conf, p_prov, p_formula = _compute_single_year_ratio(metric_name, prev_bundle, sector)
        cv, c_status, c_reason, c_conf, c_prov, c_formula = _compute_single_year_ratio(metric_name, curr_bundle, sector)

        formula = c_formula or p_formula
        prov_payload = {"previous_inputs": p_prov, "current_inputs": c_prov, "formula": formula}

        if p_status != "not_applicable" and c_status != "not_applicable":
            applicable_count += 1
            if pv is not None and cv is not None:
                populated_applicable_count += 1
                conf_samples.extend([p_conf, c_conf])
        elif cv is not None or pv is not None:
            applicable_count += 1

        # Determine distinct, non-misleading status
        if p_status == "not_applicable" or c_status == "not_applicable":
            status = "not_applicable"
            status_reason = c_reason or p_reason
            abs_chg = pct_chg = None
            deteriorated = False
            delta_vector.append(0.0)
        elif p_status == "insufficient_confidence" or c_status == "insufficient_confidence":
            status = "insufficient_confidence"
            status_reason = c_reason or p_reason
            abs_chg = pct_chg = None
            deteriorated = False
            delta_vector.append(0.0)
        elif pv is None or cv is None:
            has_ocr_fail = any("corrupt" in w.lower() or "ambiguous" in w.lower() for w in (prev_bundle.warnings + curr_bundle.warnings))
            status = "extraction_failed" if has_ocr_fail else "missing_data"
            status_reason = f"Prior: {p_reason or 'ok'} | Current: {c_reason or 'ok'}"
            abs_chg = pct_chg = None
            deteriorated = False
            delta_vector.append(0.0)
        else:
            abs_chg = round(cv - pv, 2)
            # Near-zero denominator guard for percentage change
            if abs(pv) < 0.05:
                pct_chg = None
                near_zero_note = " (Prior value near zero; % change omitted to prevent distortion.)"
            else:
                pct_chg = round(((cv - pv) / abs(pv)) * 100.0, 2)
                near_zero_note = ""

            if metric_name == "Operating Cash Flow" and abs(pv) > 1.0:
                delta_vector.append(max(-2.0, min(2.0, (cv - pv) / abs(pv))))
            else:
                delta_vector.append(max(-5.0, min(5.0, abs_chg)))

            deteriorated = False
            improved = False
            if direction == "higher_better":
                if metric_name in {"Net Profit Margin", "Return on Equity"}:
                    if abs_chg <= -3.0 or (cv < 0 and cv < pv):
                        deteriorated = True
                    elif abs_chg >= 2.0 and cv > 0:
                        improved = True
                elif metric_name == "Interest Coverage Ratio":
                    if cv < sector.interest_coverage_distress_max and cv < pv:
                        deteriorated = True
                    elif pct_chg is not None and pct_chg <= -25.0:
                        deteriorated = True
                    elif pct_chg is not None and pct_chg >= 20.0 and cv >= sector.interest_coverage_distress_max:
                        improved = True
                elif metric_name == "Current Ratio":
                    if (sector.current_ratio_distress_max and cv < sector.current_ratio_distress_max and cv < pv) or (pct_chg is not None and pct_chg <= -20.0):
                        deteriorated = True
                    elif pct_chg is not None and pct_chg >= 15.0:
                        improved = True
                elif metric_name == "Operating Cash Flow":
                    if cv < 0 and pv >= 0:
                        deteriorated = True
                    elif pct_chg is not None and pct_chg <= -30.0:
                        deteriorated = True
                    elif pct_chg is not None and pct_chg >= 20.0 and cv > 0:
                        improved = True
                else:
                    if pct_chg is not None and pct_chg <= -20.0:
                        deteriorated = True
                    elif pct_chg is not None and pct_chg >= 15.0:
                        improved = True
            else:  # lower_better (Debt-to-Equity)
                if (sector.debt_to_equity_elevated_min and cv > sector.debt_to_equity_elevated_min and cv > pv) or (pct_chg is not None and pct_chg >= 25.0) or abs_chg >= 0.5:
                    deteriorated = True
                elif pct_chg is not None and pct_chg <= -15.0:
                    improved = True

            status = "deteriorated" if deteriorated else ("improved" if improved else "stable")
            status_reason = (
                f"{'Material worsening' if deteriorated else ('Material improvement' if improved else 'Within normal YoY range')} "
                f"under {sector.display_name} thresholds.{near_zero_note}"
            )

        comparisons.append(
            RatioComparison(
                metric_name=metric_name,
                previous_value=pv,
                current_value=cv,
                abs_change=abs_chg,
                pct_change=pct_chg,
                unit=unit,
                status=status,
                status_reason=status_reason.strip(),
                formula_description=formula,
                previous_confidence=p_conf,
                current_confidence=c_conf,
                provenance_json=prov_payload,
                is_deterioration=deteriorated,
                explanation=why,
            )
        )

        if deteriorated and pv is not None and cv is not None:
            sev = "high" if metric_name in {"Interest Coverage Ratio", "Debt-to-Equity Ratio", "Operating Cash Flow", "Net Profit Margin"} else "moderate"
            contrib = weight if sev == "high" else round(weight * 0.75, 2)
            raw_score += contrib
            curr_page = c_prov[0]["page"] if c_prov else None
            prev_page = p_prov[0]["page"] if p_prov else None
            signals.append(
                RatioSignal(
                    title=f"Deterioration in {metric_name}",
                    severity=sev,
                    previous_observation=f"{metric_name}: {pv:.2f} {unit}",
                    current_observation=f"{metric_name}: {cv:.2f} {unit}" + (f" ({pct_chg:+.1f}%)" if pct_chg is not None else f" ({abs_chg:+.2f} {unit})"),
                    evidence_snippet=f"{formula}. Verified inputs moved from {pv:.2f} {unit} to {cv:.2f} {unit}. {why}",
                    page_number=curr_page,
                    previous_page_number=prev_page,
                    change_explanation=status_reason,
                    score_contribution=contrib,
                    score_reason=f"Sector-calibrated ({sector.display_name}) deterioration threshold breached.",
                    confidence_level="high" if min(p_conf, c_conf) >= 0.85 else "medium",
                    alternative_explanations=[
                        "Planned fleet/capacity capex or mandatory Ind AS 116 lease capitalization.",
                        "Temporary working-capital timing difference around March 31.",
                    ],
                )
            )

    # Check for Negative Shareholders' Equity / Capital Erosion explicitly!
    p_eq = prev_bundle.items.get("shareholders_equity")
    c_eq = curr_bundle.items.get("shareholders_equity")
    if c_eq and c_eq.extraction_confidence >= 0.60 and c_eq.normalized_amount_crores <= 0:
        worsened = p_eq is not None and c_eq.normalized_amount_crores < p_eq.normalized_amount_crores
        contrib = 24.0 if worsened else 18.0
        raw_score += contrib
        signals.append(
            RatioSignal(
                title="Negative Shareholders' Equity / Capital Erosion",
                severity="critical" if worsened else "high",
                previous_observation=(
                    f"Total Equity: {p_eq.normalized_amount_crores:,.2f} INR Cr (p.{p_eq.pdf_page_number})"
                    if p_eq else "Prior Total Equity unavailable"
                ),
                current_observation=f"Total Equity: {c_eq.normalized_amount_crores:,.2f} INR Cr (p.{c_eq.pdf_page_number})",
                evidence_snippet=f"Balance Sheet reports negative Total Equity of {c_eq.original_amount:,.2f} {c_eq.original_unit} ({c_eq.normalized_amount_crores:,.2f} INR Cr).",
                page_number=c_eq.pdf_page_number,
                previous_page_number=p_eq.pdf_page_number if p_eq else None,
                change_explanation="Negative net worth renders Debt-to-Equity and ROE undefined and indicates accumulated losses exceeding paid-up capital.",
                score_contribution=contrib,
                score_reason="Negative net worth detected on Balance Sheet.",
                confidence_level="high" if c_eq.extraction_confidence >= 0.85 else "medium",
                alternative_explanations=[
                    "Historical accumulated losses from prior industry cycle while undergoing debt-to-equity restructuring.",
                ],
            )
        )

    coverage = round(populated_applicable_count / max(applicable_count, 1), 3)
    fin_conf = round(sum(conf_samples) / len(conf_samples), 3) if conf_samples else round(min(prev_bundle.overall_confidence, curr_bundle.overall_confidence), 3)
    insufficient_financial = coverage < 0.40 or fin_conf < 0.60

    if insufficient_financial:
        # Task 8: Prevent unreliable financial data from manufacturing false warning OR safe scores
        ml_anomaly_score = 0.0
        is_outlier = False
        ml_available = False
        combined_ratio_score = 0.0
    else:
        ml_anomaly_score, is_outlier, ml_available = compute_isolation_forest_anomaly(
            delta_vector, baseline_matrix, valid_feature_count=populated_applicable_count
        )
        rule_ratio_score = round(min(100.0, raw_score), 2)
        combined_ratio_score = (
            round(min(100.0, 0.75 * rule_ratio_score + 0.25 * ml_anomaly_score), 2)
            if ml_available
            else rule_ratio_score
        )

    ml_meta = {
        "rule_ratio_score": round(min(100.0, raw_score), 2) if not insufficient_financial else 0.0,
        "isolation_forest_score": ml_anomaly_score,
        "isolation_forest_outlier": is_outlier,
        "ml_anomaly_available": ml_available,
        "ml_valid_feature_count": populated_applicable_count,
        "ml_baseline_note": "StandardScaler + IsolationForest over peer ratio deltas (disabled when <5 valid ratios populated).",
        "financial_data_coverage": coverage,
        "financial_extraction_confidence": fin_conf,
        "insufficient_financial_evidence": insufficient_financial,
        "sector_profile": sector.sector_key,
        "sector_display_name": sector.display_name,
        "sector_regulatory_framework": sector.regulatory_framework,
        "sector_requires_confirmation": sector.requires_manual_confirmation,
        "sector_warning_indicators": list(sector.key_warning_indicators),
        "sector_caveats": list(sector.caveats),
        "reporting_basis_prev": prev_bundle.reporting_basis,
        "reporting_basis_curr": curr_bundle.reporting_basis,
        "table_confidences_prev": prev_bundle.table_confidences,
        "table_confidences_curr": curr_bundle.table_confidences,
        "page_confidences_prev": prev_bundle.page_confidences,
        "page_confidences_curr": curr_bundle.page_confidences,
        "prev_line_items": list(prev_bundle.items.values()),
        "curr_line_items": list(curr_bundle.items.values()),
        "extraction_warnings": prev_bundle.warnings + curr_bundle.warnings,
    }
    return combined_ratio_score, comparisons, signals, ml_meta
