"""Accounting identity validator and OCR candidate arbitrator (never manufactures missing digits)."""

from dataclasses import dataclass, field


@dataclass
class IdentityCheckResult:
    """Result of one formal accounting identity verification."""

    check_name: str
    passed: bool
    expected_amount_crores: float | None
    observed_amount_crores: float | None
    difference_crores: float | None
    tolerance_crores: float
    involved_fields: list[str] = field(default_factory=list)
    detail: str = ""


def _close_enough(a: float, b: float, rel_tol: float = 0.015, abs_tol: float = 1.5) -> tuple[bool, float]:
    diff = abs(a - b)
    tol = max(abs_tol, abs(a) * rel_tol, abs(b) * rel_tol)
    return diff <= tol, round(diff, 2)


def validate_statement_identities(
    items_crores: dict[str, float],
    extra_ca_sum_crores: float | None = None,
    extra_cl_sum_crores: float | None = None,
    cf_extra: dict[str, float] | None = None,
    pl_extra: dict[str, float] | None = None,
) -> tuple[list[IdentityCheckResult], set[str]]:
    """Verify 6 accounting identities across extracted values (in INR Crores).

    Returns `(check_results, suspect_field_keys)`.
    """
    checks: list[IdentityCheckResult] = []
    suspect_fields: set[str] = set()

    nca = items_crores.get("non_current_assets")
    ca = items_crores.get("current_assets")
    ta = items_crores.get("total_assets")
    eq = items_crores.get("shareholders_equity")
    tl = items_crores.get("total_liabilities")
    ncl = items_crores.get("non_current_liabilities")
    cl = items_crores.get("current_liabilities")

    # 1. Assets Sum Identity: Non-current + Current Assets == Total Assets
    if nca is not None and ca is not None and ta is not None:
        s = nca + ca
        ok, diff = _close_enough(s, ta)
        checks.append(
            IdentityCheckResult(
                check_name="assets_sum_identity",
                passed=ok,
                expected_amount_crores=round(ta, 2),
                observed_amount_crores=round(s, 2),
                difference_crores=diff,
                tolerance_crores=round(max(1.5, abs(ta) * 0.015), 2),
                involved_fields=["non_current_assets", "current_assets", "total_assets"],
                detail=f"Non-current ({nca:,.2f}) + Current ({ca:,.2f}) = {s:,.2f} vs Total Assets ({ta:,.2f}).",
            )
        )
        if not ok:
            # Pinpoint which side deviates from Assets = Equity + Liabilities when total_assets == eq + tl
            if eq is not None and tl is not None and _close_enough(eq + tl, ta)[0]:
                implied_ca = ta - nca
                if abs(implied_ca - ca) > max(10.0, abs(ca) * 0.1):
                    suspect_fields.add("current_assets")
                else:
                    suspect_fields.update(["non_current_assets", "current_assets"])
            else:
                suspect_fields.update(["non_current_assets", "current_assets", "total_assets"])

    # 2. Fundamental Balance Sheet Identity: Total Equity + Total Liabilities == Total Assets
    if eq is not None and tl is not None and ta is not None:
        s = eq + tl
        ok, diff = _close_enough(s, ta)
        checks.append(
            IdentityCheckResult(
                check_name="balance_sheet_identity",
                passed=ok,
                expected_amount_crores=round(ta, 2),
                observed_amount_crores=round(s, 2),
                difference_crores=diff,
                tolerance_crores=round(max(1.5, abs(ta) * 0.015), 2),
                involved_fields=["shareholders_equity", "total_liabilities", "total_assets"],
                detail=f"Equity ({eq:,.2f}) + Liabilities ({tl:,.2f}) = {s:,.2f} vs Total Assets ({ta:,.2f}).",
            )
        )
        if not ok:
            suspect_fields.update(["shareholders_equity", "total_liabilities"])

    # 2b. Total Liabilities Sub-Check: Non-current + Current Liabilities == Total Liabilities
    if ncl is not None and cl is not None and tl is not None:
        s = ncl + cl
        ok, diff = _close_enough(s, tl)
        checks.append(
            IdentityCheckResult(
                check_name="liabilities_sum_identity",
                passed=ok,
                expected_amount_crores=round(tl, 2),
                observed_amount_crores=round(s, 2),
                difference_crores=diff,
                tolerance_crores=round(max(1.5, abs(tl) * 0.015), 2),
                involved_fields=["non_current_liabilities", "current_liabilities", "total_liabilities"],
                detail=f"Non-current Liab ({ncl:,.2f}) + Current Liab ({cl:,.2f}) = {s:,.2f} vs Total Liab ({tl:,.2f}).",
            )
        )
        if not ok:
            suspect_fields.update(["non_current_liabilities", "current_liabilities"])

    # 3. Current Asset Component Summation Identity
    inv = items_crores.get("inventory")
    rec = items_crores.get("receivables")
    cash = items_crores.get("cash_and_equivalents")
    known_ca_parts = [v for v in (inv, rec, cash) if v is not None]
    if ca is not None and known_ca_parts:
        partial = sum(known_ca_parts)
        if partial > ca * 1.02 + 1.0:
            checks.append(
                IdentityCheckResult(
                    check_name="current_assets_ge_components",
                    passed=False,
                    expected_amount_crores=round(ca, 2),
                    observed_amount_crores=round(partial, 2),
                    difference_crores=round(partial - ca, 2),
                    tolerance_crores=round(ca * 0.02 + 1.0, 2),
                    involved_fields=["current_assets", "inventory", "receivables", "cash_and_equivalents"],
                    detail=f"Sum of extracted CA components ({partial:,.2f}) exceeds Total Current Assets ({ca:,.2f}).",
                )
            )
            suspect_fields.add("current_assets")
        else:
            checks.append(
                IdentityCheckResult(
                    check_name="current_assets_ge_components",
                    passed=True,
                    expected_amount_crores=round(ca, 2),
                    observed_amount_crores=round(partial, 2),
                    difference_crores=round(ca - partial, 2),
                    tolerance_crores=round(ca * 0.02 + 1.0, 2),
                    involved_fields=["current_assets", "inventory", "receivables", "cash_and_equivalents"],
                    detail=f"Extracted CA core components ({partial:,.2f}) <= Total Current Assets ({ca:,.2f}).",
                )
            )

    if ca is not None and extra_ca_sum_crores is not None:
        ok, diff = _close_enough(extra_ca_sum_crores, ca)
        assets_ok = (nca is not None and ta is not None and _close_enough(nca + ca, ta)[0])
        checks.append(
            IdentityCheckResult(
                check_name="current_assets_full_footing",
                passed=ok,
                expected_amount_crores=round(ca, 2),
                observed_amount_crores=round(extra_ca_sum_crores, 2),
                difference_crores=diff,
                tolerance_crores=round(max(1.5, abs(ca) * 0.015), 2),
                involved_fields=["current_assets", "inventory", "receivables", "cash_and_equivalents"],
                detail=f"Full Current Assets sub-lines sum ({extra_ca_sum_crores:,.2f}) vs Total Current Assets ({ca:,.2f}).",
            )
        )
        if not ok:
            if assets_ok and extra_ca_sum_crores < ca:
                # Total Current Assets already confirmed by Non-Current + Current == Total Assets;
                # mark sub-components for probing ONLY if not already confirmed by independent tie-out (e.g., cash).
                if cash is not None and cf_extra and cf_extra.get("closing_cash") is not None and _close_enough(cash, cf_extra["closing_cash"])[0]:
                    suspect_fields.update(["inventory", "receivables"])
                else:
                    suspect_fields.update(["inventory", "receivables", "cash_and_equivalents"])
            else:
                suspect_fields.add("current_assets")

    # 4. Current Liability Component Summation Identity
    c_borr = items_crores.get("current_borrowings")
    c_ofl = items_crores.get("current_other_financial_liabilities")
    known_cl_parts = [v for v in (c_borr, c_ofl) if v is not None]
    if cl is not None and known_cl_parts:
        partial_cl = sum(known_cl_parts)
        ok_cl = partial_cl <= cl * 1.02 + 1.0
        checks.append(
            IdentityCheckResult(
                check_name="current_liabilities_ge_components",
                passed=ok_cl,
                expected_amount_crores=round(cl, 2),
                observed_amount_crores=round(partial_cl, 2),
                difference_crores=round(cl - partial_cl, 2),
                tolerance_crores=round(cl * 0.02 + 1.0, 2),
                involved_fields=["current_liabilities", "current_borrowings", "current_other_financial_liabilities"],
                detail=f"Current Borrowings + Other Fin Liab ({partial_cl:,.2f}) vs Total Current Liabilities ({cl:,.2f}).",
            )
        )
        if not ok_cl:
            suspect_fields.add("current_liabilities")

    if cl is not None and extra_cl_sum_crores is not None:
        ok, diff = _close_enough(extra_cl_sum_crores, cl)
        checks.append(
            IdentityCheckResult(
                check_name="current_liabilities_full_footing",
                passed=ok,
                expected_amount_crores=round(cl, 2),
                observed_amount_crores=round(extra_cl_sum_crores, 2),
                difference_crores=diff,
                tolerance_crores=round(max(1.5, abs(cl) * 0.015), 2),
                involved_fields=["current_liabilities", "current_borrowings", "current_other_financial_liabilities"],
                detail=f"Full Current Liabilities sub-lines sum ({extra_cl_sum_crores:,.2f}) vs Total Current Liabilities ({cl:,.2f}).",
            )
        )

    # 5. Revenue & Expense P&L Relationship
    if pl_extra:
        rev = items_crores.get("revenue")
        other_inc = pl_extra.get("other_income")
        tot_inc = pl_extra.get("total_income")
        tot_exp = pl_extra.get("total_expenses")
        pbt_ex = items_crores.get("pbt_before_exceptional") or items_crores.get("profit_before_tax")
        if rev is not None and other_inc is not None and tot_inc is not None:
            ok, diff = _close_enough(rev + other_inc, tot_inc)
            checks.append(
                IdentityCheckResult(
                    check_name="pl_total_income_identity",
                    passed=ok,
                    expected_amount_crores=round(tot_inc, 2),
                    observed_amount_crores=round(rev + other_inc, 2),
                    difference_crores=diff,
                    tolerance_crores=round(max(1.5, abs(tot_inc) * 0.015), 2),
                    involved_fields=["revenue"],
                    detail=f"Revenue ({rev:,.2f}) + Other Income ({other_inc:,.2f}) vs Total Income ({tot_inc:,.2f}).",
                )
            )
            # Only suspect Revenue if Total Income itself is plausible (>= Revenue) and still disagrees
            if not ok and tot_inc >= rev * 0.90:
                suspect_fields.add("revenue")
        if tot_inc is not None and tot_exp is not None and pbt_ex is not None:
            ok, diff = _close_enough(tot_inc - tot_exp, pbt_ex)
            checks.append(
                IdentityCheckResult(
                    check_name="pl_income_expense_pbt_identity",
                    passed=ok,
                    expected_amount_crores=round(pbt_ex, 2),
                    observed_amount_crores=round(tot_inc - tot_exp, 2),
                    difference_crores=diff,
                    tolerance_crores=round(max(1.5, abs(tot_inc) * 0.015), 2),
                    involved_fields=["profit_before_tax", "pbt_before_exceptional"],
                    detail=f"Total Income ({tot_inc:,.2f}) - Total Expenses ({tot_exp:,.2f}) vs PBT ({pbt_ex:,.2f}).",
                )
            )

    # 6. Cash Flow Statement Reconciliation
    if cf_extra:
        ocf = items_crores.get("operating_cash_flow")
        icf = cf_extra.get("investing_cash_flow")
        fcf = cf_extra.get("financing_cash_flow")
        open_c = cf_extra.get("opening_cash")
        close_c = cf_extra.get("closing_cash")
        if ocf is not None and icf is not None and fcf is not None and open_c is not None and close_c is not None:
            implied_close = open_c + ocf + icf + fcf
            ok, diff = _close_enough(implied_close, close_c, rel_tol=0.02, abs_tol=2.0)
            checks.append(
                IdentityCheckResult(
                    check_name="cash_flow_reconciliation",
                    passed=ok,
                    expected_amount_crores=round(close_c, 2),
                    observed_amount_crores=round(implied_close, 2),
                    difference_crores=diff,
                    tolerance_crores=2.0,
                    involved_fields=["operating_cash_flow"],
                    detail=f"Opening ({open_c:,.2f}) + OCF ({ocf:,.2f}) + ICF ({icf:,.2f}) + FCF ({fcf:,.2f}) = {implied_close:,.2f} vs Closing Cash ({close_c:,.2f}).",
                )
            )
            if not ok:
                suspect_fields.add("operating_cash_flow")
        if cash is not None and close_c is not None:
            ok, diff = _close_enough(cash, close_c, rel_tol=0.02, abs_tol=2.0)
            checks.append(
                IdentityCheckResult(
                    check_name="bs_cf_cash_tieout",
                    passed=ok,
                    expected_amount_crores=round(cash, 2),
                    observed_amount_crores=round(close_c, 2),
                    difference_crores=diff,
                    tolerance_crores=2.0,
                    involved_fields=["cash_and_equivalents"],
                    detail=f"BS Cash & Equivalents ({cash:,.2f}) vs Cash Flow Ending Cash ({close_c:,.2f}).",
                )
            )

    return checks, suspect_fields


def validate_cross_year_opening_closing(
    prev_closing_crores: dict[str, float],
    curr_comparative_crores: dict[str, float],
) -> list[IdentityCheckResult]:
    """Verify current-year comparative Balance Sheet figures align with prior-year audited closing balances."""
    results: list[IdentityCheckResult] = []
    for field_key in ("total_assets", "current_assets", "current_liabilities", "shareholders_equity", "receivables", "inventory", "revenue"):
        pv = prev_closing_crores.get(field_key)
        cv_comp = curr_comparative_crores.get(field_key)
        if pv is None or cv_comp is None:
            continue
        ok, diff = _close_enough(pv, cv_comp, rel_tol=0.02, abs_tol=2.5)
        results.append(
            IdentityCheckResult(
                check_name=f"yoy_comparative_consistency:{field_key}",
                passed=ok,
                expected_amount_crores=round(pv, 2),
                observed_amount_crores=round(cv_comp, 2),
                difference_crores=diff,
                tolerance_crores=round(max(2.5, abs(pv) * 0.02), 2),
                involved_fields=[field_key],
                detail=f"Prior Closing ({pv:,.2f} Cr) vs Current Report Comparative ({cv_comp:,.2f} Cr).",
            )
        )
    return results
