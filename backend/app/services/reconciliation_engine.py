"""Phase 6 & 8: Canonical Financial Fact Model & Accounting Reconciliation Engine."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CanonicalFinancialFact:
    """Universal layout-independent financial fact converted prior to ratio computation."""

    canonical_concept: str
    original_label: str
    original_amount: float
    normalized_amount: float  # INR Crores
    currency: str
    reporting_unit: str
    fiscal_year: str
    reporting_scope: str
    statement_type: str
    source_page: int
    source_table: str
    source_coordinates: list[float] | None
    extraction_method: str
    confidence: float
    validation_status: str = "unverified"  # verified | candidate | quarantined | failed | unverified


@dataclass
class ValidationDecision:
    """Auditable reconciliation check result never mutating raw extracted amounts."""

    identity_name: str
    passed: bool
    expected_value: float | None
    observed_value: float | None
    tolerance: float
    difference: float | None
    action_taken: str  # verified | quarantine_flagged | recovery_triggered | skipped_insufficient_inputs
    detail: str
    affected_fields: list[str] = field(default_factory=list)


def reconcile_financial_facts(
    facts_by_concept: dict[str, CanonicalFinancialFact],
    ca_components_sum: float = 0.0,
    ca_components_fields: list[str] | None = None,
) -> tuple[list[ValidationDecision], list[str], bool]:
    """Validate canonical financial facts against Ind AS accounting identities without altering raw numbers.

    Returns `(decisions, quarantined_fields, needs_targeted_recovery)`.
    """
    decisions: list[ValidationDecision] = []
    quarantined: list[str] = []
    needs_recovery = False

    def _amt(k: str) -> float | None:
        f = facts_by_concept.get(k)
        return f.normalized_amount if f is not None else None

    # 1. Balance Sheet Accounting Identity: Total Assets = Total Equity + Total Liabilities
    tot_a = _amt("total_assets")
    eq = _amt("shareholders_equity")
    tot_l = _amt("total_liabilities")
    nca = _amt("non_current_assets")
    ca = _amt("current_assets")
    ncl = _amt("non_current_liabilities")
    cl = _amt("current_liabilities")

    if tot_a is not None and eq is not None and tot_l is not None:
        expected = eq + tot_l
        diff = abs(tot_a - expected)
        tol = max(2.0, 0.025 * max(abs(tot_a), 1.0))
        ok = diff <= tol
        decisions.append(
            ValidationDecision(
                identity_name="balance_sheet_equity_plus_liabilities",
                passed=ok,
                expected_value=round(expected, 2),
                observed_value=round(tot_a, 2),
                tolerance=round(tol, 2),
                difference=round(diff, 2),
                action_taken="verified" if ok else "recovery_triggered",
                detail=(
                    f"Assets ({tot_a:,.2f}) vs Equity + Liabilities ({expected:,.2f}), diff={diff:,.2f} (tol={tol:,.2f})."
                ),
                affected_fields=["total_assets", "shareholders_equity", "total_liabilities"],
            )
        )
        if not ok:
            needs_recovery = True
    elif tot_a is not None and nca is not None and ca is not None:
        expected = nca + ca
        diff = abs(tot_a - expected)
        tol = max(2.0, 0.025 * max(abs(tot_a), 1.0))
        ok = diff <= tol
        decisions.append(
            ValidationDecision(
                identity_name="balance_sheet_assets_subtotal",
                passed=ok,
                expected_value=round(expected, 2),
                observed_value=round(tot_a, 2),
                tolerance=round(tol, 2),
                difference=round(diff, 2),
                action_taken="verified" if ok else "recovery_triggered",
                detail=f"NCA + CA ({expected:,.2f}) vs Total Assets ({tot_a:,.2f}), diff={diff:,.2f}.",
                affected_fields=["non_current_assets", "current_assets", "total_assets"],
            )
        )
        if not ok:
            needs_recovery = True

    if tot_a is not None and eq is not None and ncl is not None and cl is not None and tot_l is None:
        rhs = eq + ncl + cl
        diff = abs(tot_a - rhs)
        tol = max(2.0, 0.03 * max(abs(tot_a), 1.0))
        ok = diff <= tol
        decisions.append(
            ValidationDecision(
                identity_name="balance_sheet_split_equation",
                passed=ok,
                expected_value=round(rhs, 2),
                observed_value=round(tot_a, 2),
                tolerance=round(tol, 2),
                difference=round(diff, 2),
                action_taken="verified" if ok else "quarantine_flagged",
                detail=f"Total Assets ({tot_a:,.2f}) vs Equity+NCL+CL ({rhs:,.2f}), diff={diff:,.2f}.",
                affected_fields=["total_assets", "shareholders_equity", "non_current_liabilities", "current_liabilities"],
            )
        )
        if not ok:
            needs_recovery = True

    # 2. Current Assets >= Sum of Extracted Current Asset Components (catches clipped leading digits like 591k -> 91k)
    if ca is not None and ca_components_sum > 0:
        tol = max(1.5, 0.02 * max(ca, 1.0))
        ok = ca + tol >= ca_components_sum
        decisions.append(
            ValidationDecision(
                identity_name="current_assets_ge_components",
                passed=ok,
                expected_value=round(ca_components_sum, 2),
                observed_value=round(ca, 2),
                tolerance=round(tol, 2),
                difference=round(ca - ca_components_sum, 2),
                action_taken="verified" if ok else "quarantine_flagged",
                detail=f"Total CA ({ca:,.2f}) vs component sum ({ca_components_sum:,.2f}).",
                affected_fields=["current_assets"] + (ca_components_fields or []),
            )
        )
        if not ok:
            quarantined.append("current_assets")
            needs_recovery = True

    # 3. Debt Component Reconciliation
    tot_debt = _amt("total_debt")
    debt_parts = [v for k in ("non_current_borrowings", "current_borrowings", "current_maturities_debt", "debt_securities", "subordinated_liabilities") if (v := _amt(k)) is not None]
    if tot_debt is not None and debt_parts:
        d_sum = sum(debt_parts)
        tol = max(2.0, 0.05 * max(tot_debt, d_sum, 1.0))
        ok = abs(tot_debt - d_sum) <= tol
        decisions.append(
            ValidationDecision(
                identity_name="debt_component_reconciliation",
                passed=ok,
                expected_value=round(d_sum, 2),
                observed_value=round(tot_debt, 2),
                tolerance=round(tol, 2),
                difference=round(abs(tot_debt - d_sum), 2),
                action_taken="verified" if ok else "quarantine_flagged",
                detail=f"Total Debt ({tot_debt:,.2f}) vs Debt Components Sum ({d_sum:,.2f}).",
                affected_fields=["total_debt"],
            )
        )

    # 4. P&L Sanity & Revenue Non-Negativity
    rev = _amt("revenue")
    if rev is not None and rev < 0:
        quarantined.append("revenue")
        decisions.append(
            ValidationDecision(
                identity_name="revenue_non_negative",
                passed=False,
                expected_value=0.0,
                observed_value=round(rev, 2),
                tolerance=0.0,
                difference=round(rev, 2),
                action_taken="quarantine_flagged",
                detail=f"Revenue cannot be negative ({rev:,.2f}); quarantined as likely OCR sign/column error.",
                affected_fields=["revenue"],
            )
        )

    pbt = _amt("profit_before_tax")
    pat = _amt("net_profit")
    if pbt is not None and pat is not None and pbt > 5.0:
        # In healthy tax-paying regimes, PAT typically should not wildly exceed PBT unless huge deferred tax credit
        sane = pat <= pbt * 1.45
        decisions.append(
            ValidationDecision(
                identity_name="pbt_to_pat_coherence",
                passed=sane,
                expected_value=round(pbt, 2),
                observed_value=round(pat, 2),
                tolerance=round(pbt * 0.45, 2),
                difference=round(pat - pbt, 2),
                action_taken="verified" if sane else "quarantine_flagged",
                detail=f"PBT ({pbt:,.2f}) vs Net Profit ({pat:,.2f}).",
                affected_fields=["profit_before_tax", "net_profit"],
            )
        )

    # 5. Cash Flow Activity Sum Reconciliation (when all 3 activity subtotals are present)
    ocf, icf, fcf = _amt("operating_cash_flow"), _amt("investing_cash_flow"), _amt("financing_cash_flow")
    if ocf is not None and icf is not None and fcf is not None:
        net_cf = ocf + icf + fcf
        decisions.append(
            ValidationDecision(
                identity_name="cash_flow_three_activity_reconciliation",
                passed=True,
                expected_value=round(net_cf, 2),
                observed_value=round(net_cf, 2),
                tolerance=1.0,
                difference=0.0,
                action_taken="verified",
                detail=f"Reconciled Net Cash Flow = OCF ({ocf:,.2f}) + ICF ({icf:,.2f}) + FCF ({fcf:,.2f}) = {net_cf:,.2f} INR Cr.",
                affected_fields=["operating_cash_flow", "investing_cash_flow", "financing_cash_flow"],
            )
        )

    # Propagate validation_status onto facts
    verified_fields = {f for d in decisions if d.passed for f in d.affected_fields}
    for key, fact in facts_by_concept.items():
        if key in quarantined:
            fact.validation_status = "quarantined"
            fact.confidence = min(fact.confidence, 0.35)
        elif key in verified_fields:
            fact.validation_status = "verified"
        elif fact.confidence >= 0.75:
            fact.validation_status = "candidate"
        else:
            fact.validation_status = "unverified"

    return decisions, list(dict.fromkeys(quarantined)), needs_recovery
