"""Comprehensive test suite for Universal Sector-Adaptive Forensic Intelligence Engine (v4)."""

from pathlib import Path
import time
import pymupdf as fitz
import pytest

from app.services.auditor_analyzer import analyze_auditor_changes
from app.services.company_identifier import (
    identify_company_metadata,
    normalize_fiscal_year_label,
    validate_comparison_compatibility,
)
from app.services.financial_extractor import detect_unit, extract_structured_financials_from_pdf
from app.services.nlp_analyzer import analyze_financial_language
from app.services.scoring_engine import run_forensic_comparison
from app.services.section_classifier import IdentifiedSection
from app.services.sector_profiles import SECTOR_PROFILES, resolve_sector_profile


def _sec(sec_type: str, title: str, text: str, page: int = 12, quality: float = 0.95) -> IdentifiedSection:
    return IdentifiedSection(
        section_type=sec_type,
        title=title,
        start_page=page,
        end_page=page,
        extraction_quality=quality,
        word_count=len(text.split()),
        text_content=f"[Page {page}]\n{text}",
        tables_json=[],
    )


def _make_pharma_pdf(path: Path, fy_label: str, cin: str, profit_crores: float) -> Path:
    doc = fitz.open()
    p0 = doc.new_page()
    p0.insert_text(
        (72, 72),
        f"Zenith Pharmaceuticals Limited\nAnnual Report {fy_label}\n"
        f"CIN: {cin}\nBSE Code: 532999\nNSE Symbol: ZENITHPHAR\n"
        "Active Pharmaceutical Ingredients (API), Formulations, USFDA ANDA approvals, WHO-GMP plant.\n"
        "Prepared in accordance with Ind AS (Companies Indian Accounting Standards Rules, 2015).",
    )
    p1 = doc.new_page()
    p1.insert_text(
        (72, 72),
        f"Independent Auditor's Report\nTo the Members of Zenith Pharmaceuticals Limited\n"
        f"For the year ended 31 March {fy_label[-2:] if len(fy_label) >= 7 else '2023'}\n"
        "Emphasis of Matter: USFDA import alert inspection observations at Unit II.\n"
        "Key Audit Matters: Impairment testing of R&D intangible assets and ANDA filings.",
    )
    p2 = doc.new_page()
    p2.insert_text((50, 50), f"Standalone Balance Sheet as at 31 March 20{fy_label[-2:]}\nAmounts in INR Crores", fontsize=9)
    y = 90
    bs_rows = [
        ("Particulars", "Note", f"FY {fy_label.replace('FY ', '')}"),
        ("Property, Plant and Equipment", "3", "420.50"),
        ("Inventories", "7", "185.00"),
        ("Trade receivables", "8", "210.00"),
        ("Cash and cash equivalents", "9", "95.00"),
        ("Total current assets", "", "510.00"),
        ("Total equity", "11", "540.00"),
        ("Long-term borrowings", "12", "120.00"),
        ("Short-term borrowings", "18", "45.00"),
        ("Total current liabilities", "", "220.00"),
    ]
    for lbl, note, val in bs_rows:
        p2.insert_text((50, y), lbl, fontsize=9)
        if note:
            p2.insert_text((260, y), note, fontsize=9)
        p2.insert_text((350, y), val, fontsize=9)
        y += 18

    p3 = doc.new_page()
    p3.insert_text((50, 50), f"Standalone Statement of Profit and Loss for the year ended 31 March 20{fy_label[-2:]}\nAmounts in INR Crores", fontsize=9)
    y = 90
    pl_rows = [
        ("Particulars", "Note", f"FY {fy_label.replace('FY ', '')}"),
        ("Revenue from operations", "20", "980.00"),
        ("Cost of materials consumed", "22", "410.00"),
        ("Finance costs", "25", "18.00"),
        ("Profit before tax", "", f"{profit_crores + 12.0:.2f}"),
        ("Profit for the year", "", f"{profit_crores:.2f}"),
    ]
    for lbl, note, val in pl_rows:
        p3.insert_text((50, y), lbl, fontsize=9)
        if note:
            p3.insert_text((260, y), note, fontsize=9)
        p3.insert_text((350, y), val, fontsize=9)
        y += 18

    p4 = doc.new_page()
    p4.insert_text((50, 50), "Standalone Cash Flow Statement\nAmounts in INR Crores", fontsize=9)
    y = 90
    cf_rows = [
        ("Particulars", f"FY {fy_label.replace('FY ', '')}"),
        ("Net cash generated from operating activities", "112.00"),
    ]
    for lbl, val in cf_rows:
        p4.insert_text((50, y), lbl, fontsize=9)
        p4.insert_text((350, y), val, fontsize=9)
        y += 18

    p5 = doc.new_page()
    p5.insert_text((50, 50), "Standalone Financial Statements - Note 18: Borrowings\nAmounts in INR Crores", fontsize=9)
    y = 90
    notes_rows = [
        ("Particulars", f"FY {fy_label.replace('FY ', '')}"),
        ("Current maturities of long-term debt", "25.00"),
    ]
    for lbl, val in notes_rows:
        p5.insert_text((50, y), lbl, fontsize=9)
        p5.insert_text((350, y), val, fontsize=9)
        y += 18

    doc.save(str(path))
    doc.close()
    return path


def test_all_12_sector_profiles_coverage():
    assert len(SECTOR_PROFILES) >= 12
    expected_keys = {
        "bank",
        "nbfc",
        "insurance",
        "airline",
        "infrastructure",
        "technology",
        "manufacturing",
        "pharmaceuticals",
        "fmcg",
        "energy_utilities",
        "real_estate",
        "general",
    }
    assert expected_keys.issubset(set(SECTOR_PROFILES.keys()))

    ins = resolve_sector_profile("Life Insurance (IRDAI)")
    assert ins.sector_key == "insurance"
    assert ins.current_ratios_applicable is False
    assert "IRDAI" in ins.regulatory_framework

    pharma = resolve_sector_profile("Pharmaceuticals & API")
    assert pharma.sector_key == "pharmaceuticals"
    assert pharma.requires_manual_confirmation is False

    gen = resolve_sector_profile("Miscellaneous Conglomerate")
    assert gen.sector_key == "general"
    assert gen.requires_manual_confirmation is True


def test_company_identifier_and_compatibility_guards(tmp_path: Path):
    fy_lbl, yr = normalize_fiscal_year_label("2022-2023")
    assert fy_lbl == "FY 2022-23" and yr == 2023

    pdf_path = _make_pharma_pdf(tmp_path / "zenith_fy23.pdf", "FY 2022-23", "L24230MH1995PLC089111", 84.0)
    meta = identify_company_metadata(pdf_path)
    assert meta.cin == "L24230MH1995PLC089111"
    assert meta.bse_code == "532999"
    assert meta.nse_symbol == "ZENITHPHAR"
    assert meta.detected_sector_key == "pharmaceuticals"
    assert "Ind AS" in meta.accounting_standard
    assert "Zenith Pharmaceuticals" in (meta.legal_name or "")

    # Cross-CIN, chronological inversion, and scope mismatch rejections
    errs = validate_comparison_compatibility(
        "Zenith Pharmaceuticals Limited",
        {"cin": "L24230MH1995PLC089111", "legal_name": "Zenith Pharmaceuticals Limited"},
        {"cin": "L65920MH1994PLC080618", "legal_name": "Apex Commercial Bank Limited"},
        "FY 2023-24",
        "FY 2022-23",
        "standalone",
        "consolidated",
    )
    assert len(errs) >= 4
    assert any("CIN" in e for e in errs)
    assert any("Chronological" in e for e in errs)
    assert any("reporting scopes" in e for e in errs)


def test_universal_units_and_generalized_borrowings_note(tmp_path: Path):
    assert detect_unit("Consolidated Financials\n(INR in Billions)") == ("INR Billions", 100.0)
    assert detect_unit("Balance Sheet\n(Amounts in Rupees)") == ("INR Rupees", 1e-7)

    pdf_path = _make_pharma_pdf(tmp_path / "zenith_fy24.pdf", "FY 2023-24", "L24230MH1995PLC089111", 70.0)
    res = extract_structured_financials_from_pdf(
        pdf_path,
        company_name="Zenith Pharmaceuticals Limited",
        fiscal_year="FY 2023-24",
    )
    fields = res.items
    assert "current_maturities_debt" in fields
    assert fields["current_maturities_debt"].normalized_amount_crores == pytest.approx(25.0)
    assert len(res.table_confidences) >= 2
    assert len(res.page_confidences) >= 4


def test_auditor_resignation_nlp_crar_solvency_and_boilerplate_suppression():
    prev_aud = _sec("independent_auditors_report", "Independent Auditor's Report", "Unmodified opinion on standalone financial statements.", page=30)
    curr_aud = _sec(
        "independent_auditors_report",
        "Independent Auditor's Report",
        "Statutory auditor resigned prior to AGM completion; Form ADT-3 filed regarding casual vacancy "
        "and inability to obtain sufficient audit evidence on inter-corporate deposits.",
        page=34,
    )
    aud_score, aud_signals = analyze_auditor_changes(
        {"independent_auditors_report": prev_aud},
        {"independent_auditors_report": curr_aud},
    )
    assert aud_score > 0
    assert any("Resignation" in s.title or "Casual Vacancy" in s.title for s in aud_signals)

    prev_mda = {
        "md_and_a": _sec("md_and_a", "MDA", "Liquidity remains comfortable with strong internal controls.", page=12)
    }
    curr_mda = {
        "md_and_a": _sec(
            "md_and_a",
            "MDA",
            "Capital adequacy ratio CRAR declined below minimum regulatory norms alongside "
            "refinancing risk on maturing NCDs. There has been no default on statutory dues and no material uncertainty.",
            page=15,
        )
    }
    nlp_score, nlp_signals, _ = analyze_financial_language(prev_mda, curr_mda)
    assert nlp_score > 0
    titles = " | ".join(s.title for s in nlp_signals)
    assert "Capital Adequacy" in titles or "Refinancing" in titles
    # Boilerplate "no material uncertainty" must NOT fire a going-concern/uncertainty alarm
    assert "Going Concern Uncertainty" not in titles


def test_scoring_dimensions_and_deduplication():
    prev = [
        _sec("independent_auditors_report", "Independent Auditor's Report", "Clean audit opinion with no qualifications.", page=20),
        _sec("md_and_a", "MDA", "Stable performance across operating segments.", page=10),
    ]
    curr = [
        _sec(
            "independent_auditors_report",
            "Independent Auditor's Report",
            "Material uncertainty related to going concern due to continuing losses and default risk. "
            "Statutory auditor resigned with Form ADT-3 filed.",
            page=24,
        ),
        _sec(
            "md_and_a",
            "MDA",
            "Material uncertainty related to going concern, debt restructuring discussions, "
            "and refinancing wall pressure.",
            page=12,
        ),
    ]
    assessment = run_forensic_comparison(prev, curr, prev_quality=0.95, curr_quality=0.95, sector_name="Aviation")
    dims = assessment.model_comparison["risk_dimensions"]
    assert {"financial_distress", "governance", "accounting", "regulatory", "disclosure"}.issubset(dims.keys())
    assert all(f.financial_relevance and f.recommended_verification for f in assessment.flags)


def test_universal_api_workflows_async_dedup_export_and_sectors(isolated_env):
    client, tmp_path = isolated_env

    prev_pdf = _make_pharma_pdf(tmp_path / "z_fy23.pdf", "FY 2022-23", "L24230MH1995PLC089111", 84.0)
    curr_pdf = _make_pharma_pdf(tmp_path / "z_fy24.pdf", "FY 2023-24", "L24230MH1995PLC089111", 42.0)

    sec_res = client.get("/api/v1/sectors")
    assert sec_res.status_code == 200
    assert len(sec_res.json()) >= 12

    # Upload previously unseen company PDF via async workflow with auto_create_company=true
    with prev_pdf.open("rb") as f:
        up1 = client.post(
            "/api/v1/reports/upload-async",
            data={"fiscal_year": "FY 2022-23", "auto_create_company": "true"},
            files={"file": ("z_fy23.pdf", f, "application/pdf")},
        )
    assert up1.status_code == 202
    job1 = up1.json()
    for _ in range(30):
        job1 = client.get(f"/api/v1/upload-jobs/{job1['id']}").json()
        if job1["status"] in {"completed", "failed"}:
            break
        time.sleep(0.1)
    assert job1["status"] == "completed", job1.get("error_message")
    cid = job1["company_id"]
    r1_id = job1["report_id"]

    # Upload second FY PDF — auto-matched to same company by CIN!
    with curr_pdf.open("rb") as f:
        up2 = client.post(
            "/api/v1/reports/upload-async",
            data={"fiscal_year": "FY 2023-24", "auto_create_company": "true"},
            files={"file": ("z_fy24.pdf", f, "application/pdf")},
        )
    assert up2.status_code == 202
    job2 = up2.json()
    for _ in range(30):
        job2 = client.get(f"/api/v1/upload-jobs/{job2['id']}").json()
        if job2["status"] in {"completed", "failed"}:
            break
        time.sleep(0.1)
    assert job2["status"] == "completed"
    assert job2["company_id"] == cid
    r2_id = job2["report_id"]

    # Update sector endpoint
    patch_sec = client.patch(
        f"/api/v1/companies/{cid}/sector",
        json={"sector": "Pharmaceuticals & Healthcare"},
    )
    assert patch_sec.status_code == 200
    assert patch_sec.json()["sector"] == "Pharmaceuticals & Healthcare"

    # Run comparison TWICE and check dashboard KPI deduplication
    cmp1 = client.post(
        "/api/v1/analyses/compare",
        json={"company_id": cid, "previous_report_id": r1_id, "current_report_id": r2_id},
    )
    assert cmp1.status_code == 201
    run_id = cmp1.json()["id"]

    cmp2 = client.post(
        "/api/v1/analyses/compare",
        json={"company_id": cid, "previous_report_id": r1_id, "current_report_id": r2_id},
    )
    assert cmp2.status_code == 201

    dash = client.get("/api/v1/dashboard").json()
    assert dash["total_analyses"] == 1
    assert len(dash["recent_analyses"]) == 1

    # Export formats (json, markdown, html)
    for fmt in ("json", "markdown", "html"):
        exp = client.get(f"/api/v1/analyses/{run_id}/export?format={fmt}")
        assert exp.status_code == 200
        assert "attachment" in exp.headers.get("content-disposition", "")
