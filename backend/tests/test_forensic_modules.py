"""Unit tests for all 6 forensic analysis modules and scoring engine."""

from app.services.accounting_policy_analyzer import analyze_accounting_policies
from app.services.auditor_analyzer import analyze_auditor_changes
from app.services.contingent_liability_analyzer import analyze_contingent_liabilities
from app.services.financial_analyzer import analyze_financial_ratios
from app.services.nlp_analyzer import analyze_financial_language
from app.services.related_party_analyzer import analyze_related_party_transactions
from app.services.scoring_engine import run_forensic_comparison
from app.services.section_classifier import IdentifiedSection


def _sec(sec_type: str, title: str, text: str, page: int = 10, tables: list | None = None) -> IdentifiedSection:
    return IdentifiedSection(
        section_type=sec_type,
        title=title,
        start_page=page,
        end_page=page,
        extraction_quality=0.95,
        word_count=len(text.split()),
        text_content=f"[Page {page}]\n{text}",
        tables_json=tables or [],
    )


def test_auditor_analyzer_catches_new_qualification_and_ignores_negation():
    prev = {
        "independent_auditors_report": _sec(
            "independent_auditors_report",
            "Independent Auditor's Report",
            "In our opinion the financial statements give a true and fair view. No material weakness was identified in internal financial controls.",
            page=40,
        )
    }
    curr = {
        "independent_auditors_report": _sec(
            "independent_auditors_report",
            "Independent Auditor's Report",
            "Basis for Qualified Opinion: We were unable to obtain sufficient audit evidence on inter-corporate deposits. Material uncertainty related to going concern exists.",
            page=42,
        )
    }
    score, signals = analyze_auditor_changes(prev, curr)
    assert score >= 50.0
    titles = [s.title for s in signals]
    assert any("Qualified" in t for t in titles)
    assert any("Going Concern" in t for t in titles)


def test_accounting_policy_distinguishes_statutory_ind_as_from_discretionary():
    prev = {
        "accounting_policies": _sec(
            "accounting_policies",
            "Significant Accounting Policies",
            "Depreciation is charged over 10 years. Revenue recognition follows AS 9.",
            page=70,
        )
    }
    curr_statutory = {
        "accounting_policies": _sec(
            "accounting_policies",
            "Significant Accounting Policies",
            "Revenue recognition was modified upon mandatory adoption of Ind AS 115 notified by Ministry of Corporate Affairs.",
            page=72,
        )
    }
    stat_score, stat_signals = analyze_accounting_policies(prev, curr_statutory)
    assert stat_score < 15.0
    assert stat_signals[0].severity == "low"

    curr_discretionary = {
        "accounting_policies": _sec(
            "accounting_policies",
            "Significant Accounting Policies",
            "Depreciation policy was revised and extended the useful life of plant machinery from 10 years to 25 years.",
            page=72,
        )
    }
    disc_score, disc_signals = analyze_accounting_policies(prev, curr_discretionary)
    assert disc_score >= 20.0
    assert disc_signals[0].severity == "high"


def test_related_party_and_contingent_analyzers():
    prev = {
        "related_party_transactions": _sec(
            "related_party_transactions",
            "Related Party Transactions",
            "Loans and advances given to associate companies stood at INR 200.00 crore.",
            page=90,
        ),
        "contingent_liabilities": _sec(
            "contingent_liabilities",
            "Contingent Liabilities",
            "Total contingent liabilities toward tax disputes stood at INR 150.00 crore.",
            page=95,
        ),
    }
    curr = {
        "related_party_transactions": _sec(
            "related_party_transactions",
            "Related Party Transactions",
            "Loans and advances given to associate companies rose to INR 950.00 crore on unsecured and interest-free terms.",
            page=92,
        ),
        "contingent_liabilities": _sec(
            "contingent_liabilities",
            "Contingent Liabilities",
            "Total contingent liabilities escalated to INR 620.00 crore following invocation of guarantee and penalty orders.",
            page=98,
        ),
    }
    rpt_score, rpt_sigs = analyze_related_party_transactions(prev, curr)
    cl_score, cl_sigs = analyze_contingent_liabilities(prev, curr)
    assert rpt_score >= 25.0 and len(rpt_sigs) >= 1
    assert cl_score >= 25.0 and len(cl_sigs) >= 1


def test_nlp_and_financial_ratios_and_unified_scoring():
    prev_secs = [
        _sec("md_and_a", "MD&A", "Operations remained stable with comfortable liquidity and steady collections.", page=12),
        _sec(
            "balance_sheet",
            "Balance Sheet",
            "",
            page=50,
            tables=[
                [
                    ["Particulars", "FY18", "FY17"],
                    ["Total Current Assets", "1000", "900"],
                    ["Inventories", "100", "90"],
                    ["Trade receivables", "200", "180"],
                    ["Total Current Liabilities", "500", "480"],
                    ["Total Borrowings", "600", "550"],
                    ["Total Equity", "1000", "920"],
                ]
            ],
        ),
        _sec(
            "profit_and_loss",
            "P&L",
            "",
            page=52,
            tables=[
                [
                    ["Particulars", "FY18", "FY17"],
                    ["Revenue from operations", "1200", "1100"],
                    ["Profit before finance costs and tax", "300", "280"],
                    ["Finance costs", "60", "55"],
                    ["Profit for the year", "180", "160"],
                ]
            ],
        ),
        _sec(
            "cash_flow",
            "Cash Flow",
            "",
            page=54,
            tables=[[["Particulars", "FY18", "FY17"], ["Net cash generated from operating activities", "210", "190"]]],
        ),
    ]
    curr_secs = [
        _sec(
            "md_and_a",
            "MD&A",
            "Severe liquidity stress and delayed payments on non-convertible debentures triggered debt restructuring and regulatory investigation.",
            page=14,
        ),
        _sec(
            "balance_sheet",
            "Balance Sheet",
            "",
            page=51,
            tables=[
                [
                    ["Particulars", "FY19", "FY18"],
                    ["Total Current Assets", "700", "1000"],
                    ["Inventories", "120", "100"],
                    ["Trade receivables", "420", "200"],
                    ["Total Current Liabilities", "1100", "500"],
                    ["Total Borrowings", "1800", "600"],
                    ["Total Equity", "700", "1000"],
                ]
            ],
        ),
        _sec(
            "profit_and_loss",
            "P&L",
            "",
            page=53,
            tables=[
                [
                    ["Particulars", "FY19", "FY18"],
                    ["Revenue from operations", "900", "1200"],
                    ["Profit before finance costs and tax", "110", "300"],
                    ["Finance costs", "190", "60"],
                    ["Profit for the year", "-95", "180"],
                ]
            ],
        ),
        _sec(
            "cash_flow",
            "Cash Flow",
            "",
            page=55,
            tables=[[["Particulars", "FY19", "FY18"], ["Net cash used in operating activities", "-160", "210"]]],
        ),
    ]

    result = run_forensic_comparison(prev_secs, curr_secs, prev_quality=0.95, curr_quality=0.95)
    assert result.overall_score > 20.0
    assert result.category_scores["financial_language"] >= 40.0
    assert result.category_scores["financial_ratios"] >= 40.0
    assert len(result.metrics) == 10
    assert all(len(f.alternative_explanations) >= 1 for f in result.flags)
