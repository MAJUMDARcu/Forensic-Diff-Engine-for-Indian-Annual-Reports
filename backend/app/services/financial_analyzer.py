"""Module F: Financial Ratio extraction, comparison, and Isolation Forest anomaly detection."""

from dataclasses import dataclass, field
import re
import numpy as np
from sklearn.ensemble import IsolationForest

from app.services.section_classifier import IdentifiedSection


@dataclass
class ExtractedFinancials:
    """Core financial statement line items parsed from a single annual report."""

    current_assets: float | None = None
    inventory: float | None = None
    receivables: float | None = None
    cash_and_equivalents: float | None = None
    current_liabilities: float | None = None
    total_debt: float | None = None
    shareholders_equity: float | None = None
    revenue: float | None = None
    ebit: float | None = None
    interest_expense: float | None = None
    net_profit: float | None = None
    operating_cash_flow: float | None = None
    cogs: float | None = None
    source_pages: dict[str, int] = field(default_factory=dict)


@dataclass
class RatioComparison:
    """Single ratio value across prior and current years."""

    metric_name: str
    previous_value: float | None
    current_value: float | None
    abs_change: float | None
    pct_change: float | None
    unit: str
    is_deterioration: bool
    explanation: str


@dataclass
class RatioSignal:
    """Forensic flag generated from material financial ratio deterioration."""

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


LINE_ITEM_PATTERNS: list[tuple[str, list[re.Pattern[str]]]] = [
    ("current_assets", [re.compile(r"\btotal\s+current\s+assets\b", re.I), re.compile(r"^current\s+assets\b", re.I)]),
    ("inventory", [re.compile(r"\binventories\b", re.I)]),
    ("receivables", [re.compile(r"\btrade\s+receivables\b", re.I), re.compile(r"\breceivables\b", re.I)]),
    ("cash_and_equivalents", [re.compile(r"\bcash\s+and\s+cash\s+equivalents\b", re.I)]),
    ("current_liabilities", [re.compile(r"\btotal\s+current\s+liabilities\b", re.I), re.compile(r"^current\s+liabilities\b", re.I)]),
    ("total_debt", [re.compile(r"\btotal\s+(?:debt|borrowings)\b", re.I), re.compile(r"\bborrowings\b", re.I)]),
    ("shareholders_equity", [re.compile(r"\btotal\s+equity\b", re.I), re.compile(r"\bshareholders['’]?\s+funds\b", re.I), re.compile(r"\bnet\s+worth\b", re.I)]),
    ("revenue", [re.compile(r"\brevenue\s+from\s+operations\b", re.I), re.compile(r"\btotal\s+income\b", re.I)]),
    ("ebit", [re.compile(r"\bprofit\s+before\s+(?:interest\s+and\s+tax|finance\s+costs\s+and\s+tax|exceptional\s+items\s+and\s+tax)\b", re.I), re.compile(r"\bebit\b", re.I)]),
    ("interest_expense", [re.compile(r"\bfinance\s+costs?\b", re.I), re.compile(r"\binterest\s+expense\b", re.I)]),
    ("net_profit", [re.compile(r"\bprofit\s+(?:\(?loss\)?\s+)?for\s+the\s+(?:year|period)\b", re.I), re.compile(r"\bnet\s+profit\b", re.I), re.compile(r"\bprofit\s+after\s+tax\b", re.I)]),
    ("operating_cash_flow", [re.compile(r"\bnet\s+cash\s+(?:generated\s+from|used\s+in|from)\s+operating\s+activities\b", re.I), re.compile(r"\boperating\s+cash\s+flow\b", re.I)]),
    ("cogs", [re.compile(r"\bcost\s+of\s+materials\s+consumed\b", re.I), re.compile(r"\bcost\s+of\s+goods\s+sold\b", re.I)]),
]

# Matches numbers including parenthesized negatives like (1,245.50) or -1245.50
TABLE_NUMBER_RE = re.compile(r"(\(?-?\d[\d,]*(?:\.\d+)?\)?)")


def _parse_number(token: str) -> float | None:
    s = token.strip()
    if not s:
        return None
    negative = False
    if s.startswith("(") and s.endswith(")"):
        negative = True
        s = s[1:-1]
    s = s.replace(",", "").strip()
    try:
        val = float(s)
    except ValueError:
        return None
    if 1990 <= val <= 2035 and "." not in s:
        return None
    return -val if negative else val


def extract_financial_items(sections: dict[str, IdentifiedSection]) -> ExtractedFinancials:
    """Parse key Balance Sheet, P&L, and Cash Flow figures from structured tables and text."""
    fin = ExtractedFinancials()
    relevant_keys = ("balance_sheet", "profit_and_loss", "cash_flow", "notes_to_accounts")

    for sec_key in relevant_keys:
        sec = sections.get(sec_key)
        if not sec:
            continue

        # 1. Structured tables first (prefer first numeric column = Current Year in Indian statements)
        for table in sec.tables_json:
            for row in table:
                if not row:
                    continue
                label = " ".join(c for c in row[:2] if c).strip()
                if not label:
                    continue
                for field_name, pats in LINE_ITEM_PATTERNS:
                    if getattr(fin, field_name) is not None:
                        continue
                    if any(p.search(label) for p in pats):
                        for cell in row[1:]:
                            val = _parse_number(cell)
                            if val is not None:
                                setattr(fin, field_name, val)
                                fin.source_pages[field_name] = sec.start_page
                                break

        # 2. Line-by-line fallback in `[Page N]` text
        current_page = sec.start_page
        for line in sec.text_content.splitlines():
            line_s = line.strip()
            if line_s.startswith("[Page ") and line_s.endswith("]"):
                try:
                    current_page = int(line_s[6:-1])
                except ValueError:
                    pass
                continue
            for field_name, pats in LINE_ITEM_PATTERNS:
                if getattr(fin, field_name) is not None:
                    continue
                if any(p.search(line_s) for p in pats):
                    # Take the first valid numeric token after the label match
                    nums = [_parse_number(m.group(1)) for m in TABLE_NUMBER_RE.finditer(line_s)]
                    valid_nums = [n for n in nums if n is not None]
                    if valid_nums:
                        setattr(fin, field_name, valid_nums[0])
                        fin.source_pages[field_name] = current_page

    return fin


def _safe_div(num: float | None, den: float | None) -> float | None:
    if num is None or den is None or abs(den) < 1e-9:
        return None
    return round(num / den, 4)


def compute_ratios(fin: ExtractedFinancials) -> dict[str, float | None]:
    """Compute the 10 core forensic financial ratios."""
    quick_num = None
    if fin.current_assets is not None:
        quick_num = fin.current_assets - (fin.inventory or 0.0)
    elif fin.cash_and_equivalents is not None or fin.receivables is not None:
        quick_num = (fin.cash_and_equivalents or 0.0) + (fin.receivables or 0.0)

    ebit_val = fin.ebit
    if ebit_val is None and fin.net_profit is not None and fin.interest_expense is not None:
        ebit_val = fin.net_profit + fin.interest_expense

    return {
        "Current Ratio": _safe_div(fin.current_assets, fin.current_liabilities),
        "Quick Ratio": _safe_div(quick_num, fin.current_liabilities),
        "Debt-to-Equity Ratio": _safe_div(fin.total_debt, fin.shareholders_equity),
        "Interest Coverage Ratio": _safe_div(ebit_val, fin.interest_expense),
        "Operating Cash Flow": round(fin.operating_cash_flow, 2) if fin.operating_cash_flow is not None else None,
        "Net Profit Margin": _safe_div(fin.net_profit, fin.revenue),
        "Return on Equity": _safe_div(fin.net_profit, fin.shareholders_equity),
        "Receivables Turnover": _safe_div(fin.revenue, fin.receivables),
        "Inventory Turnover": _safe_div(fin.cogs or fin.revenue, fin.inventory),
        "Cash Flow to Net Profit Ratio": _safe_div(fin.operating_cash_flow, fin.net_profit),
    }


RATIO_RULES: dict[str, dict] = {
    "Current Ratio": {
        "unit": "x",
        "direction": "higher_better",
        "why": "Measures short-term liquidity buffer against obligations due within 12 months.",
        "weight": 16.0,
    },
    "Quick Ratio": {
        "unit": "x",
        "direction": "higher_better",
        "why": "Tests immediate near-cash liquidity excluding illiquid inventory.",
        "weight": 14.0,
    },
    "Debt-to-Equity Ratio": {
        "unit": "x",
        "direction": "lower_better",
        "why": "Elevated leverage magnifies refinancing and default risk during credit tightening.",
        "weight": 18.0,
    },
    "Interest Coverage Ratio": {
        "unit": "x",
        "direction": "higher_better",
        "why": "Indicates operating earnings capacity to service finance costs; <1.5x signals acute debt stress.",
        "weight": 20.0,
    },
    "Operating Cash Flow": {
        "unit": "amount",
        "direction": "higher_better",
        "why": "Negative or collapsing operating cash flow forces reliance on debt rollovers.",
        "weight": 18.0,
    },
    "Net Profit Margin": {
        "unit": "%",
        "direction": "higher_better",
        "why": "Tracks bottom-line profitability resilience.",
        "weight": 12.0,
    },
    "Return on Equity": {
        "unit": "%",
        "direction": "higher_better",
        "why": "Measures shareholder capital efficiency and earnings erosion.",
        "weight": 10.0,
    },
    "Receivables Turnover": {
        "unit": "x",
        "direction": "higher_better",
        "why": "Sharp drops can indicate aggressive revenue booking or uncollectible customer dues.",
        "weight": 14.0,
    },
    "Inventory Turnover": {
        "unit": "x",
        "direction": "higher_better",
        "why": "Slowing inventory turnover may mask obsolete stock or overstated current assets.",
        "weight": 10.0,
    },
    "Cash Flow to Net Profit Ratio": {
        "unit": "x",
        "direction": "higher_better",
        "why": "Measures earnings quality; ratio < 0.5x suggests paper profits not converting into cash.",
        "weight": 18.0,
    },
}


# Synthetic healthy baseline cohort (ex-ante normal corporate YoY ratio changes)
# Used solely when external peer history isn't passed, so IsolationForest has a valid reference fit.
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
) -> tuple[float, bool]:
    """Score a YoY ratio delta vector with IsolationForest fitted strictly on baseline data.

    Returns (normalized_anomaly_score_0_to_100, is_outlier).
    """
    train_x = training_matrix if training_matrix is not None and len(training_matrix) >= 6 else _HEALTHY_YOY_BASELINE
    model = IsolationForest(contamination=0.1, random_state=42, n_estimators=100)
    model.fit(train_x)
    sample = np.array([delta_vector], dtype=float)
    raw_decision = float(model.decision_function(sample)[0])  # negative => more anomalous
    pred = int(model.predict(sample)[0])
    # Map decision_function centered at IsolationForest's mathematical boundary (0.0 -> 50.0)
    norm = max(0.0, min(100.0, 50.0 - raw_decision * 220.0))
    return round(norm, 2), pred == -1


def analyze_financial_ratios(
    prev_sections: dict[str, IdentifiedSection],
    curr_sections: dict[str, IdentifiedSection],
    baseline_matrix: np.ndarray | None = None,
) -> tuple[float, list[RatioComparison], list[RatioSignal], dict]:
    """Compare all 10 financial ratios across two years and flag significant deterioration."""
    prev_fin = extract_financial_items(prev_sections)
    curr_fin = extract_financial_items(curr_sections)
    prev_ratios = compute_ratios(prev_fin)
    curr_ratios = compute_ratios(curr_fin)

    comparisons: list[RatioComparison] = []
    signals: list[RatioSignal] = []
    raw_score = 0.0
    delta_vector: list[float] = []

    for metric_name, cfg in RATIO_RULES.items():
        pv = prev_ratios.get(metric_name)
        cv = curr_ratios.get(metric_name)
        abs_chg = round(cv - pv, 4) if (pv is not None and cv is not None) else None
        pct_chg = round(((cv - pv) / abs(pv)) * 100.0, 2) if (pv is not None and cv is not None and abs(pv) > 1e-6) else None

        # Determine relative delta for IsolationForest vector
        if metric_name == "Operating Cash Flow" and pv is not None and cv is not None and abs(pv) > 1e-6:
            delta_vector.append(max(-2.0, min(2.0, (cv - pv) / abs(pv))))
        elif abs_chg is not None:
            delta_vector.append(max(-5.0, min(5.0, abs_chg)))
        else:
            delta_vector.append(0.0)

        deteriorated = False
        if pv is not None and cv is not None:
            if cfg["direction"] == "higher_better":
                if (pct_chg is not None and pct_chg <= -20.0) or (cv < 1.0 and metric_name in {"Current Ratio", "Interest Coverage Ratio"} and cv < pv):
                    deteriorated = True
                if metric_name == "Operating Cash Flow" and cv < 0 and pv >= 0:
                    deteriorated = True
                if metric_name == "Cash Flow to Net Profit Ratio":
                    if fin_curr_negative_loss_and_burn := (
                        curr_fin.operating_cash_flow is not None
                        and curr_fin.net_profit is not None
                        and curr_fin.operating_cash_flow < 0
                        and curr_fin.net_profit <= 0
                        and curr_fin.operating_cash_flow < curr_fin.net_profit
                    ):
                        deteriorated = True
                    elif cv < 0.5 and pv >= 0.7:
                        deteriorated = True
            else:  # lower_better (Debt-to-Equity)
                if (pct_chg is not None and pct_chg >= 25.0) or (abs_chg is not None and abs_chg >= 0.5):
                    deteriorated = True

        comparisons.append(
            RatioComparison(
                metric_name=metric_name,
                previous_value=pv,
                current_value=cv,
                abs_change=abs_chg,
                pct_change=pct_chg,
                unit=cfg["unit"],
                is_deterioration=deteriorated,
                explanation=cfg["why"],
            )
        )

        if deteriorated and pv is not None and cv is not None:
            sev = "high" if (metric_name in {"Interest Coverage Ratio", "Debt-to-Equity Ratio", "Operating Cash Flow", "Cash Flow to Net Profit Ratio"}) else "moderate"
            contrib = cfg["weight"] if sev == "high" else round(cfg["weight"] * 0.75, 2)
            raw_score += contrib
            # Locate best page reference from financial statements
            page_ref = (
                curr_fin.source_pages.get("total_debt")
                or curr_fin.source_pages.get("operating_cash_flow")
                or curr_fin.source_pages.get("net_profit")
                or curr_fin.source_pages.get("current_assets")
            )
            prev_page_ref = (
                prev_fin.source_pages.get("total_debt")
                or prev_fin.source_pages.get("operating_cash_flow")
                or prev_fin.source_pages.get("net_profit")
                or prev_fin.source_pages.get("current_assets")
            )
            signals.append(
                RatioSignal(
                    title=f"Deterioration in {metric_name}",
                    severity=sev,
                    previous_observation=f"{metric_name}: {pv:.2f} ({cfg['unit']})",
                    current_observation=f"{metric_name}: {cv:.2f} ({cfg['unit']})" + (f" ({pct_chg:+.1f}%)" if pct_chg is not None else ""),
                    evidence_snippet=f"Computed {metric_name} moved from {pv:.2f} to {cv:.2f}. {cfg['why']}",
                    page_number=page_ref,
                    previous_page_number=prev_page_ref,
                    change_explanation=f"{metric_name} worsened materially year-over-year. {cfg['why']}",
                    score_contribution=contrib,
                    score_reason=f"Quantitative threshold breached for {metric_name}.",
                    confidence_level="high" if pct_chg is not None else "medium",
                    alternative_explanations=[
                        "Major planned capacity expansion (capex) or Ind AS 116 lease capitalization increasing reported debt/interest.",
                        "Temporary working-capital build ahead of seasonal demand or major project milestone billing.",
                    ],
                )
            )

    ml_anomaly_score, is_outlier = compute_isolation_forest_anomaly(delta_vector, baseline_matrix)
    rule_ratio_score = round(min(100.0, raw_score), 2)
    combined_ratio_score = round(min(100.0, 0.75 * rule_ratio_score + 0.25 * ml_anomaly_score), 2)

    ml_meta = {
        "rule_ratio_score": rule_ratio_score,
        "isolation_forest_score": ml_anomaly_score,
        "isolation_forest_outlier": is_outlier,
        "available_ratios_count": sum(1 for c in comparisons if c.current_value is not None),
    }
    return combined_ratio_score, comparisons, signals, ml_meta
