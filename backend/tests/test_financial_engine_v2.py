"""Comprehensive regression tests for Forensic Financial Engine v2 (Tasks 3, 4, 5, 6, 8, 9)."""

from pathlib import Path
import pymupdf as fitz
import pytest

from app.services.financial_analyzer import analyze_financial_ratios
from app.services.financial_extractor import (
    detect_unit,
    extract_structured_financials_from_pdf,
    parse_indian_amount,
)
from app.services.scoring_engine import run_forensic_comparison
from app.services.sector_profiles import resolve_sector_profile
from app.services.section_classifier import IdentifiedSection


def _sec(sec_type: str, title: str, text: str = "", page: int = 10, tables: list | None = None, quality: float = 0.95) -> IdentifiedSection:
    return IdentifiedSection(
        section_type=sec_type,
        title=title,
        start_page=page,
        end_page=page,
        extraction_quality=quality,
        word_count=len(text.split()),
        text_content=f"[Page {page}]\n{text}" if text else "",
        tables_json=tables or [],
    )


def test_unit_normalization_and_indian_number_parsing():
    assert detect_unit("Balance Sheet as at 31 March 2018\n(` in Lakhs)") == ("INR Lakhs", 0.01)
    assert detect_unit("Statement of Profit and Loss\nAmounts in INR Crores") == ("INR Crores", 1.0)
    assert detect_unit("Consolidated Financials\n(Rs. in Millions)") == ("INR Millions", 0.1)
    assert detect_unit("Amounts in Ta_khs\n(OCR degraded header)") == ("INR Lakhs", 0.01)

    val_neg, conf_neg = parse_indian_amount("(76,762)")
    assert val_neg == -76762.0 and conf_neg >= 0.85

    val_ind, conf_ind = parse_indian_amount("23,28,653")
    assert val_ind == 2328653.0 and conf_ind >= 0.9

    val_cr, conf_cr = parse_indian_amount("(1,269,539)")
    assert val_cr == -1269539.0 and conf_cr >= 0.85

    val_nil, _ = parse_indian_amount("—")
    assert val_nil == 0.0

    # Noisy corrupted OCR text must yield None or low confidence rather than fabricating large jumps
    noisy_val, noisy_conf = parse_indian_amount("26$14:")
    assert noisy_val is None or noisy_conf < 0.6


def test_synthetic_pdf_table_extraction_note_avoidance_and_fy_mapping(tmp_path: Path):
    """Verify synthetic Ind AS PDF avoids Note column numbers, honors INR Lakhs -> Crores, and maps FY columns."""
    pdf_path = tmp_path / "synthetic_corp_fy19.pdf"
    doc = fitz.open()

    # Page 1: Cover
    p0 = doc.new_page()
    p0.insert_text((72, 72), "Synthetic Aviation Services Ltd\nAnnual Report 2018-19")

    # Page 2: Standalone Balance Sheet (INR in Lakhs)
    p1 = doc.new_page()
    y = 72
    p1.insert_text((45, y), "Standalone Balance Sheet as at March 31, 2019", fontsize=10)
    y += 16
    p1.insert_text((45, y), "(INR in Lakhs)", fontsize=9)
    y += 18
    bs_rows = [
        ("Particulars", "Note", "2018-19", "2017-18"),
        ("Non-current assets", "", "", ""),
        ("Property, plant and equipment", "3", "10,000", "11,000"),
        ("Total non-current assets", "", "10,000", "11,000"),
        ("Current assets", "", "", ""),
        ("Inventories", "8", "1,200", "1,000"),
        ("Trade receivables", "10", "2,400", "1,800"),
        ("Cash and cash equivalents", "11", "500", "600"),
        ("Total current assets", "", "6,000", "5,500"),
        ("Total Assets", "", "16,000", "16,500"),
        ("EQUITY AND LIABILITIES", "", "", ""),
        ("Total equity", "", "4,000", "5,000"),
        ("Non-current liabilities", "", "", ""),
        ("Borrowings", "19", "3,000", "3,200"),
        ("Current liabilities", "", "", ""),
        ("Borrowings", "24", "1,000", "800"),
        ("Total current liabilities", "", "8,000", "7,000"),
    ]
    for lbl, note, v19, v18 in bs_rows:
        p1.insert_text((45, y), lbl, fontsize=9)
        if note:
            p1.insert_text((260, y), note, fontsize=9)
        if v19:
            p1.insert_text((350, y), v19, fontsize=9)
        if v18:
            p1.insert_text((450, y), v18, fontsize=9)
        y += 16

    # Page 3: Standalone P&L (INR in Lakhs)
    p2 = doc.new_page()
    y = 72
    p2.insert_text((45, y), "Standalone Statement of Profit and Loss for the year ended March 31, 2019", fontsize=10)
    y += 16
    p2.insert_text((45, y), "(INR in Lakhs)", fontsize=9)
    y += 18
    pl_rows = [
        ("Particulars", "Note", "2018-19", "2017-18"),
        ("Revenue from operations", "29", "18,000", "16,000"),
        ("Cost of materials consumed", "30", "7,200", "6,400"),
        ("Finance costs", "32", "400", "350"),
        ("Profit before tax", "", "1,200", "1,400"),
        ("Profit / (Loss) for the year", "", "900", "1,050"),
    ]
    for lbl, note, v19, v18 in pl_rows:
        p2.insert_text((45, y), lbl, fontsize=9)
        if note:
            p2.insert_text((260, y), note, fontsize=9)
        if v19:
            p2.insert_text((350, y), v19, fontsize=9)
        if v18:
            p2.insert_text((450, y), v18, fontsize=9)
        y += 16

    # Page 4: Standalone Cash Flow Statement
    p3 = doc.new_page()
    y = 72
    p3.insert_text((45, y), "Standalone Cash Flow Statement for the year ended March 31, 2019", fontsize=10)
    y += 16
    p3.insert_text((45, y), "(INR in Lakhs)", fontsize=9)
    y += 18
    cf_rows = [
        ("Particulars", "2018-19", "2017-18"),
        ("Net cash generated from operating activities", "1,500", "1,300"),
    ]
    for lbl, v19, v18 in cf_rows:
        p3.insert_text((45, y), lbl, fontsize=9)
        p3.insert_text((350, y), v19, fontsize=9)
        p3.insert_text((450, y), v18, fontsize=9)
        y += 16

    doc.save(pdf_path)
    doc.close()

    bundle = extract_structured_financials_from_pdf(pdf_path, "Synthetic Aviation Services Ltd", "FY 2018-19")
    assert bundle.reporting_basis == "standalone"
    # Verify INR Lakhs -> Crores normalization (18,000 Lakhs = 180.00 Cr) and NOT Note 29
    assert bundle.items["revenue"].normalized_amount_crores == pytest.approx(180.0, abs=0.01)
    assert bundle.items["revenue"].pdf_page_number == 3
    assert bundle.items["interest_expense"].normalized_amount_crores == pytest.approx(4.0, abs=0.01)
    assert bundle.items["total_debt"].normalized_amount_crores == pytest.approx(40.0, abs=0.01)
    assert bundle.items["current_assets"].normalized_amount_crores == pytest.approx(60.0, abs=0.01)
    assert bundle.items["current_liabilities"].normalized_amount_crores == pytest.approx(80.0, abs=0.01)
    assert bundle.items["operating_cash_flow"].normalized_amount_crores == pytest.approx(15.0, abs=0.01)
    assert bundle.items["shareholders_equity"].normalized_amount_crores == pytest.approx(40.0, abs=0.01)
    assert bundle.comparative_values_crores["shareholders_equity"] == pytest.approx(50.0, abs=0.01)


def test_standalone_and_consolidated_separation_prevents_basis_mixing(tmp_path: Path):
    """If FY1 has both Consolidated & Standalone while FY2 has only Standalone, engine must match Standalone for both."""
    pdf1 = tmp_path / "fy1_both.pdf"
    pdf2 = tmp_path / "fy2_standalone_only.pdf"

    d1 = fitz.open()
    p1 = d1.new_page()
    p1.insert_text((45, 50), "Standalone Balance Sheet as at 31 March 2018\n(INR in Crores)", fontsize=10)
    for y, (lbl, val) in enumerate(
        [
            ("Particulars", "2017-18"),
            ("Total equity", "100"),
            ("Total current assets", "50"),
            ("Total current liabilities", "25"),
        ],
        start=6,
    ):
        p1.insert_text((45, y * 16), lbl, fontsize=9)
        p1.insert_text((360, y * 16), val, fontsize=9)

    p2 = d1.new_page()
    p2.insert_text((45, 50), "Consolidated Balance Sheet as at 31 March 2018\n(INR in Crores)", fontsize=10)
    for y, (lbl, val) in enumerate(
        [
            ("Particulars", "2017-18"),
            ("Total equity", "999"),
            ("Total current assets", "800"),
            ("Total current liabilities", "200"),
        ],
        start=6,
    ):
        p2.insert_text((45, y * 16), lbl, fontsize=9)
        p2.insert_text((360, y * 16), val, fontsize=9)
    d1.save(pdf1)
    d1.close()

    d2 = fitz.open()
    p3 = d2.new_page()
    p3.insert_text((45, 50), "Standalone Balance Sheet as at 31 March 2019\n(INR in Crores)", fontsize=10)
    for y, (lbl, val) in enumerate(
        [
            ("Particulars", "2018-19"),
            ("Total equity", "120"),
            ("Total current assets", "60"),
            ("Total current liabilities", "30"),
        ],
        start=6,
    ):
        p3.insert_text((45, y * 16), lbl, fontsize=9)
        p3.insert_text((360, y * 16), val, fontsize=9)
    d2.save(pdf2)
    d2.close()

    _, metrics, _, meta = analyze_financial_ratios(
        {}, {}, prev_pdf_path=pdf1, curr_pdf_path=pdf2, company_name="TestCo", sector_name="Manufacturing"
    )
    cr = next(m for m in metrics if m.metric_name == "Current Ratio")
    # Standalone FY1 CR = 50/25 = 2.00 (NOT Consolidated 800/200 = 4.00)
    assert cr.previous_value == pytest.approx(2.0, abs=0.01)
    assert cr.current_value == pytest.approx(2.0, abs=0.01)
    assert meta["reporting_basis_prev"] == "standalone"
    assert {item.reporting_basis for item in meta["prev_line_items"]} == {"standalone"}


def test_negative_equity_losses_near_zero_denominator_and_sector_awareness():
    """Verify negative equity guards, near-zero pct suppression, missing COGS handling, and sector profiles."""
    assert resolve_sector_profile("Jet Airways (Aviation)").sector_key == "airline"
    assert resolve_sector_profile("DHFL Housing Finance NBFC").sector_key == "nbfc"
    assert resolve_sector_profile("HDFC Bank").sector_key == "bank"
    assert resolve_sector_profile("Tata Motors Manufacturing").sector_key == "manufacturing"
    assert resolve_sector_profile("Infosys IT Services").sector_key == "technology"

    prev_secs = [
        _sec(
            "balance_sheet",
            "BS",
            tables=[
                [
                    ["Particulars", "FY18", "FY17"],
                    ["Total Current Assets", "500", "480"],
                    ["Inventories", "100", "95"],
                    ["Trade receivables", "200", "180"],
                    ["Total Current Liabilities", "1000", "900"],
                    ["Total Borrowings", "900", "850"],
                    ["Total Equity", "-200", "-100"],
                ]
            ],
        ),
        _sec(
            "profit_and_loss",
            "P&L",
            tables=[
                [
                    ["Particulars", "FY18", "FY17"],
                    ["Revenue from operations", "2000", "1900"],
                    ["Profit before finance costs and tax", "2", "150"],  # ICR = 2 / 100 = 0.02 (near zero!)
                    ["Finance costs", "100", "90"],
                    ["Profit for the year", "-120", "40"],
                ]
            ],
        ),
        _sec(
            "cash_flow",
            "CF",
            tables=[[["Particulars", "FY18"], ["Net cash generated from operating activities", "50"]]],
        ),
    ]
    curr_secs = [
        _sec(
            "balance_sheet",
            "BS",
            tables=[
                [
                    ["Particulars", "FY19", "FY18"],
                    ["Total Current Assets", "300", "500"],
                    ["Inventories", "90", "100"],
                    ["Trade receivables", "100", "200"],
                    ["Total Current Liabilities", "1500", "1000"],
                    ["Total Borrowings", "1100", "900"],
                    ["Total Equity", "-600", "-200"],
                ]
            ],
        ),
        _sec(
            "profit_and_loss",
            "P&L",
            tables=[
                [
                    ["Particulars", "FY19", "FY18"],
                    ["Revenue from operations", "1800", "2000"],
                    ["Profit before finance costs and tax", "-400", "2"],
                    ["Finance costs", "120", "100"],
                    ["Profit for the year", "-520", "-120"],
                ]
            ],
        ),
        _sec(
            "cash_flow",
            "CF",
            tables=[[["Particulars", "FY19"], ["Net cash generated from operating activities", "40"]]],
        ),
    ]

    # Test Airline sector: Inventory turnover without COGS -> not_applicable (NOT missing or substituted with Revenue)
    _, metrics_air, signals_air, _ = analyze_financial_ratios(
        {s.section_type: s for s in prev_secs},
        {s.section_type: s for s in curr_secs},
        sector_name="Aviation / Airline",
    )
    by_name = {m.metric_name: m for m in metrics_air}
    assert by_name["Debt-to-Equity Ratio"].status == "not_applicable"
    assert by_name["Return on Equity"].status == "not_applicable"
    assert by_name["Operating Cash Flow to Net Profit Ratio"].status == "not_applicable"
    assert by_name["Inventory Turnover"].status == "not_applicable"
    # Prior ICR was 0.02 (< 0.05 threshold), so pct_change MUST be None instead of a fake huge percentage!
    assert by_name["Interest Coverage Ratio"].previous_value == pytest.approx(0.02)
    assert by_name["Interest Coverage Ratio"].pct_change is None
    assert by_name["Interest Coverage Ratio"].status == "deteriorated"
    assert any("Negative Shareholders' Equity" in s.title for s in signals_air)

    # Test Manufacturing sector without COGS -> Inventory Turnover must be missing_data, not 0 or revenue-based!
    _, metrics_mfg, _, _ = analyze_financial_ratios(
        {s.section_type: s for s in prev_secs},
        {s.section_type: s for s in curr_secs},
        sector_name="Manufacturing",
    )
    mfg_inv = next(m for m in metrics_mfg if m.metric_name == "Inventory Turnover")
    assert mfg_inv.status == "missing_data"
    assert mfg_inv.current_value is None

    # Test Banking sector: Current & Quick ratio and D/E are not applicable under RBI Schedule III
    _, metrics_bank, _, _ = analyze_financial_ratios(
        {s.section_type: s for s in prev_secs},
        {s.section_type: s for s in curr_secs},
        sector_name="HDFC Bank",
    )
    assert next(m for m in metrics_bank if m.metric_name == "Current Ratio").status == "not_applicable"
    assert next(m for m in metrics_bank if m.metric_name == "Debt-to-Equity Ratio").status == "not_applicable"


def test_scoring_engine_protects_against_missing_financial_data():
    """Task 8: Missing financial tables must trigger insufficient_evidence rather than awarding fake 0-risk dilution."""
    prev = [_sec("auditor", "Auditor", "Clean audit opinion with no qualifications.", page=40)]
    curr = [_sec("auditor", "Auditor", "Basis for Qualified Opinion: Material uncertainty on going concern.", page=42)]
    res = run_forensic_comparison(prev, curr, prev_quality=0.95, curr_quality=0.95, sector_name="Manufacturing")

    assert "financial_ratios" in res.insufficient_evidence_categories
    assert res.financial_data_coverage == 0.0
    assert any(f.is_extraction_warning and f.category == "financial_ratios" for f in res.flags)
    # Every metric should be missing_data, NEVER stable
    assert all(m.status in {"missing_data", "extraction_failed", "not_applicable", "insufficient_confidence"} for m in res.metrics)


def test_authentic_jet_airways_ground_truth_verification():
    """Task 6 & 9: Independent ground-truth check against real Jet Airways FY 2017-18 & FY 2018-19 PDFs if present."""
    repo_root = Path(__file__).resolve().parents[2]
    reports_dir = repo_root / "data" / "annual_reports"
    r23_matches = list(reports_dir.glob("*5326170318.pdf"))
    r24_matches = list(reports_dir.glob("*Annual_report_for_FY_2018_19.pdf"))
    if not r23_matches or not r24_matches:
        pytest.skip("Authentic Jet Airways PDFs not present in data/annual_reports/")

    _, metrics, signals, meta = analyze_financial_ratios(
        {},
        {},
        prev_pdf_path=r23_matches[0],
        curr_pdf_path=r24_matches[0],
        company_name="Jet Airways (India) Limited",
        prev_fiscal_year="FY 2017-18",
        curr_fiscal_year="FY 2018-19",
        sector_name="Aviation / Airline",
    )
    assert meta["sector_display_name"] == "Commercial Aviation / Airlines"
    by_name = {m.metric_name: m for m in metrics}

    # Verify FY 2017-18 ground-truth calculations against R23 Standalone (pp. 91-93, Note 26 p. 120)
    assert by_name["Operating Cash Flow"].previous_value == pytest.approx(1697.64, rel=0.01)
    assert by_name["Net Profit Margin"].previous_value == pytest.approx(-3.30, abs=0.05)
    assert by_name["Interest Coverage Ratio"].previous_value == pytest.approx(0.09, abs=0.02)
    assert by_name["Receivables Turnover"].previous_value == pytest.approx(17.82, rel=0.02)

    # Verify FY 2018-19 clean digital OCR ground-truth ratios
    assert by_name["Operating Cash Flow"].current_value == pytest.approx(1833.83, rel=0.01)
    assert by_name["Net Profit Margin"].current_value == pytest.approx(-24.01, abs=0.10)
    assert by_name["Interest Coverage Ratio"].current_value == pytest.approx(-4.64, abs=0.05)

    # Verify negative equity & net loss guards + asset arithmetic defect protection on scanned p.46
    curr_items = {li.canonical_field: li for li in meta["curr_line_items"]}
    assert curr_items["shareholders_equity"].normalized_amount_crores == pytest.approx(-12695.39, abs=1.0)
    assert curr_items["shareholders_equity"].pdf_page_number == 46
    assert by_name["Debt-to-Equity Ratio"].status == "not_applicable"
    assert by_name["Return on Equity"].status == "not_applicable"
    assert by_name["Operating Cash Flow to Net Profit Ratio"].status == "not_applicable"
    assert by_name["Inventory Turnover"].status == "not_applicable"
    assert by_name["Current Ratio"].previous_value == pytest.approx(0.50, abs=0.01)
    assert by_name["Current Ratio"].current_value == pytest.approx(0.27, abs=0.01)
    assert by_name["Current Ratio"].status == "deteriorated"
    assert by_name["Quick Ratio"].status == "insufficient_confidence"
    assert by_name["Receivables Turnover"].current_value == pytest.approx(27.18, abs=0.10)
    assert any("Negative Shareholders' Equity" in s.title for s in signals)
