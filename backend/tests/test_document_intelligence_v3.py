"""Phase 3 Regression Tests: Document Intelligence, OpenCV Deskew, Consistency Checks, Notes, & Analyst Audit."""

from pathlib import Path
import cv2
import numpy as np
import pymupdf as fitz
import pytest

from app.services.consistency_validator import (
    validate_cross_year_opening_closing,
    validate_statement_identities,
)
from app.services.document_intelligence import (
    classify_page_content,
    detect_table_boundaries,
    estimate_skew_angle,
    preprocess_scan_image,
)
from app.services.financial_analyzer import analyze_financial_ratios
from app.services.financial_extractor import extract_structured_financials_from_pdf
from app.services.pdf_extractor import PageExtraction, extract_pdf_document
from app.services.scoring_engine import run_forensic_comparison
from app.services.section_classifier import classify_sections


def test_page_classifier_distinguishes_all_four_types():
    nat = classify_page_content(1, "Independent Auditor's Report " + ("fair presentation " * 15), image_count=0)
    assert nat.page_type == "native_text" and nat.should_run_ocr is False

    mix = classify_page_content(2, "Management Discussion and Analysis " + ("growth margin " * 15), image_count=2)
    assert mix.page_type == "mixed_content" and mix.should_run_ocr is False

    scn = classify_page_content(3, "  12  ", image_count=1)
    assert scn.page_type == "scanned" and scn.should_run_ocr is True

    corrupt = classify_page_content(
        4,
        "Standalone Balance Sheet flnanc:ial st_atements totai current llabilities 26$14: 1,416,Q90 Con panies t.1sh " * 5,
        image_count=2,
    )
    assert corrupt.page_type == "low_quality_ocr_scan" and corrupt.should_run_ocr is True


def test_opencv_deskew_and_skewed_scanned_pdf_layout(tmp_path: Path):
    """Build a synthetic 1.8-degree skewed scanned PDF (layout 1: Steel/Manufacturing) and recover exact table values."""
    # First create crisp digital page and rasterize it into a rotated image PDF
    src_pdf = tmp_path / "clean_temp.pdf"
    d = fitz.open()
    p = d.new_page(width=612, height=792)
    p.insert_text((45, 55), "Bharat Heavy Alloys Ltd - Standalone Balance Sheet as at March 31, 2024", fontsize=11)
    p.insert_text((45, 72), "(Amounts in INR Crores)", fontsize=9)
    # Draw crisp table grid lines so Hough deskew and table contour detection exercise real geometry
    p.draw_rect(fitz.Rect(40, 88, 560, 290), color=(0, 0, 0), width=1.0)
    rows = [
        ("Particulars", "2023-24", "2022-23"),
        ("Non-current assets", "", ""),
        ("Total non-current assets", "1,200.00", "1,100.00"),
        ("Current assets", "", ""),
        ("Inventories", "300.00", "250.00"),
        ("Trade receivables", "450.00", "400.00"),
        ("Total current assets", "900.00", "800.00"),
        ("Total Assets", "2,100.00", "1,900.00"),
        ("Total equity", "1,000.00", "950.00"),
        ("Total current liabilities", "600.00", "550.00"),
        ("Total liabilities", "1,100.00", "950.00"),
    ]
    for idx, (lbl, v24, v23) in enumerate(rows):
        y = 108 + idx * 17
        p.insert_text((50, y), lbl, fontsize=9)
        if v24:
            p.insert_text((360, y), v24, fontsize=9)
        if v23:
            p.insert_text((465, y), v23, fontsize=9)
    d.save(src_pdf)
    d.close()

    # Render & rotate by +1.8 degrees to simulate crooked scanner feed, embed back as raster scan-only PDF
    doc_r = fitz.open(src_pdf)
    pix = doc_r[0].get_pixmap(dpi=220)
    doc_r.close()
    arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, pix.n).copy()
    bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)

    h, w = bgr.shape[:2]
    mat = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), 1.8, 1.0)
    skewed = cv2.warpAffine(bgr, mat, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=(255, 255, 255))

    detected_angle = estimate_skew_angle(cv2.cvtColor(skewed, cv2.COLOR_BGR2GRAY))
    assert abs(detected_angle) >= 1.0
    fixed, used_angle = preprocess_scan_image(skewed, mode="deskew_300dpi")
    assert abs(used_angle) >= 1.0
    tbl_boxes = detect_table_boundaries(fixed, scale=220 / 72.0)
    assert len(tbl_boxes) >= 1

    skew_img_path = tmp_path / "skewed_scan.png"
    cv2.imwrite(str(skew_img_path), skewed)
    scan_pdf = tmp_path / "skewed_steel_scan.pdf"
    sd = fitz.open()
    sp = sd.new_page(width=612, height=792)
    sp.insert_image(fitz.Rect(0, 0, 612, 792), filename=str(skew_img_path))
    sd.save(scan_pdf)
    sd.close()

    bundle = extract_structured_financials_from_pdf(scan_pdf, "Bharat Heavy Alloys Ltd", "FY 2023-24", "standalone")
    assert bundle.items["current_assets"].normalized_amount_crores == pytest.approx(900.0, abs=1.0)
    assert bundle.items["current_liabilities"].normalized_amount_crores == pytest.approx(600.0, abs=1.0)
    assert bundle.items["shareholders_equity"].normalized_amount_crores == pytest.approx(1000.0, abs=1.0)
    assert bundle.items["receivables"].normalized_amount_crores == pytest.approx(450.0, abs=1.0)
    assert any(c["check"] == "assets_sum_identity" and c["passed"] for c in bundle.arithmetic_checks)


def test_mixed_content_and_clean_digital_layouts(tmp_path: Path):
    """Test two additional distinct layouts: mixed native+image PDF and clean IT services digital PDF."""
    mixed_pdf = tmp_path / "mixed_nbfc.pdf"
    md = fitz.open()
    # Page 1: native digital governance text + tiny image badge (mixed_content)
    p1 = md.new_page()
    p1.insert_text(
        (45, 60),
        "Deccan FinServe Ltd - Report on Corporate Governance Pursuant to SEBI LODR Regulations.\n"
        "The Board of Directors reviewed risk management policies, audit committee disclosures, and stakeholder governance compliance.",
        fontsize=10,
    )
    badge = np.full((30, 80, 3), 230, dtype=np.uint8)
    badge_path = tmp_path / "badge.png"
    cv2.imwrite(str(badge_path), badge)
    p1.insert_image(fitz.Rect(480, 40, 560, 70), filename=str(badge_path))
    # Page 2: clean P&L
    p2 = md.new_page()
    p2.insert_text((45, 50), "Standalone Statement of Profit and Loss for the year ended March 31, 2024\n(INR in Crores)", fontsize=10)
    for y, (lbl, c1, c2) in enumerate([("Particulars", "2023-24", "2022-23"), ("Revenue from operations", "4500.00", "4100.00"), ("Finance costs", "180.00", "160.00"), ("Profit for the year", "620.00", "510.00")], start=6):
        p2.insert_text((45, y * 16), lbl, fontsize=9)
        p2.insert_text((350, y * 16), c1, fontsize=9)
        p2.insert_text((450, y * 16), c2, fontsize=9)
    md.save(mixed_pdf)
    md.close()

    ext = extract_pdf_document(mixed_pdf)
    assert ext.pages[0].page_type == "mixed_content"
    assert ext.pages[1].page_type == "native_text"
    b = extract_structured_financials_from_pdf(mixed_pdf, "Deccan FinServe Ltd", "FY 2023-24", "standalone")
    assert b.items["revenue"].normalized_amount_crores == pytest.approx(4500.0)
    assert b.items["net_profit"].normalized_amount_crores == pytest.approx(620.0)


def test_accounting_consistency_validator_all_six_identities():
    good = {
        "non_current_assets": 500.0,
        "current_assets": 300.0,
        "total_assets": 800.0,
        "shareholders_equity": 400.0,
        "non_current_liabilities": 250.0,
        "current_liabilities": 150.0,
        "total_liabilities": 400.0,
        "inventory": 80.0,
        "receivables": 120.0,
        "cash_and_equivalents": 50.0,
        "current_borrowings": 40.0,
        "current_other_financial_liabilities": 60.0,
        "revenue": 1000.0,
        "pbt_before_exceptional": 150.0,
        "operating_cash_flow": 180.0,
    }
    checks, suspects = validate_statement_identities(
        good,
        extra_ca_sum_crores=300.0,
        extra_cl_sum_crores=150.0,
        cf_extra={"investing_cash_flow": -100.0, "financing_cash_flow": -50.0, "opening_cash": 20.0, "closing_cash": 50.0},
        pl_extra={"other_income": 50.0, "total_income": 1050.0, "total_expenses": 900.0},
    )
    assert len(checks) >= 9
    assert all(c.passed for c in checks)
    assert not suspects

    cross = validate_cross_year_opening_closing({"total_assets": 750.0, "revenue": 900.0}, {"total_assets": 750.0, "revenue": 900.0})
    assert all(c.passed for c in cross)

    # Corrupted Current Assets (clipped leading digit) must be caught cleanly
    bad = dict(good, current_assets=30.0)
    _, bad_suspects = validate_statement_identities(bad, extra_ca_sum_crores=300.0)
    assert "current_assets" in bad_suspects


def test_multipage_notes_classification_and_scoring_suppression():
    """Verify multi-page Notes spanning across pages without Auditor hijacking, and provisional suppression on unreadable scans."""
    pages = [
        PageExtraction(
            page_number=32,
            text="Independent Auditor's Report\nWe have audited the financial statements comprising the Balance Sheet, Statement of Profit and Loss, Cash Flow Statement and Significant Accounting Policies.",
            char_count=200,
            extraction_quality=0.82,
        ),
        PageExtraction(
            page_number=86,
            text="NOTE 45: CONTINGENT LIABILITIES ANO COMMITMENTS\nIncome tax disputes INR 120 crore.",
            char_count=120,
            extraction_quality=0.80,
            ocr_applied=True,
            page_type="low_quality_ocr_scan",
        ),
        PageExtraction(
            page_number=87,
            text="B. Commitments\nEstimated contracts remaining to be executed INR 450 crore.",
            char_count=110,
            extraction_quality=0.80,
            ocr_applied=True,
            page_type="low_quality_ocr_scan",
        ),
        PageExtraction(
            page_number=89,
            text="NOTE 47: RELATED PARTY RELATIONSHIPS, TRANSACTIONS AND BALANCES\nJet Lite Subsidiary disclosures.",
            char_count=110,
            extraction_quality=0.80,
            ocr_applied=True,
            page_type="low_quality_ocr_scan",
        ),
        PageExtraction(
            page_number=90,
            text="Particulars\nLoans and advances granted to Subsidiary INR 350 crore.",
            char_count=100,
            extraction_quality=0.80,
            ocr_applied=True,
            page_type="low_quality_ocr_scan",
        ),
    ]
    secs = classify_sections(pages)
    by_type = {s.section_type: s for s in secs}
    # Auditor report intro sentence must NOT falsely create a balance_sheet section on p.32
    assert "balance_sheet" not in by_type
    assert by_type["contingent_liabilities"].start_page == 86
    assert by_type["contingent_liabilities"].end_page == 87
    assert by_type["related_party_transactions"].start_page == 89
    assert by_type["related_party_transactions"].end_page == 90

    # Unreadable scanned critical sections suppress definitive overall rating
    unreadable_aud = by_type["independent_auditors_report"]
    unreadable_aud.extraction_quality = 0.25
    unreadable_aud.extraction_status = "unreadable_scan"
    res = run_forensic_comparison([], [unreadable_aud], prev_quality=0.90, curr_quality=0.30, sector_name="Aviation")
    assert "auditor_concerns" in res.insufficient_evidence_categories
    assert "Provisional / Insufficient Evidence" in res.risk_band


def test_jet_airways_phase3_recovers_current_ratio_and_receivables_exact():
    """Verify Phase 3 OpenCV 300 DPI + consistency logic fixes both Current Ratio (0.27x) and Receivables Turnover (27.18x) on R24."""
    repo_root = Path(__file__).resolve().parents[2]
    r23 = list((repo_root / "data" / "annual_reports").glob("*5326170318.pdf"))
    r24 = list((repo_root / "data" / "annual_reports").glob("*Annual_report_for_FY_2018_19.pdf"))
    if not r23 or not r24:
        pytest.skip("Authentic Jet Airways PDFs not present.")

    _, metrics, _, _ = analyze_financial_ratios(
        {},
        {},
        prev_pdf_path=r23[0],
        curr_pdf_path=r24[0],
        company_name="Jet Airways (India) Limited",
        prev_fiscal_year="FY 2017-18",
        curr_fiscal_year="FY 2018-19",
        sector_name="Airline / Aviation",
    )
    by_name = {m.metric_name: m for m in metrics}
    assert by_name["Current Ratio"].previous_value == pytest.approx(0.50, abs=0.01)
    assert by_name["Current Ratio"].current_value == pytest.approx(0.27, abs=0.01)
    assert by_name["Current Ratio"].status == "deteriorated"

    assert by_name["Receivables Turnover"].previous_value == pytest.approx(17.82, abs=0.05)
    assert by_name["Receivables Turnover"].current_value == pytest.approx(27.18, abs=0.10)

    # Quick Ratio remains honestly guarded as insufficient_confidence due to physical crease on Inventory (44,111)
    assert by_name["Quick Ratio"].status == "insufficient_confidence"
    assert by_name["Interest Coverage Ratio"].current_value == pytest.approx(-4.64, abs=0.05)
    assert by_name["Operating Cash Flow"].current_value == pytest.approx(1833.83, rel=0.01)
    assert by_name["Net Profit Margin"].current_value == pytest.approx(-24.01, abs=0.10)
