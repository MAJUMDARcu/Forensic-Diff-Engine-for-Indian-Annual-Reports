"""Comprehensive test suite for Universal Adaptive Forensic Document Intelligence Engine (v5)."""

from __future__ import annotations

from pathlib import Path
import time
import pymupdf as fitz
import pytest

from app.services.company_identifier import identify_company_metadata
from app.services.extraction_providers import (
    ExtractionRouter,
    OptionalMultimodalAIProvider,
    PyMuPDFLayoutProvider,
    PyMuPDFNativeProvider,
)
from app.services.financial_analyzer import analyze_financial_ratios, compute_isolation_forest_anomaly
from app.services.financial_extractor import extract_structured_financials_from_pdf
from app.services.ontology_loader import load_financial_ontology, match_concept_from_ontology
from app.services.reconciliation_engine import CanonicalFinancialFact, reconcile_financial_facts
from app.services.sector_profiles import SECTOR_PROFILES, resolve_sector_profile


def _build_layout_variant_pdf(
    pdf_path: Path,
    *,
    company_name: str,
    cin: str,
    sector_text: str,
    fy_label: str,
    unit_header: str,
    mult_from_crores: float,
    omit_particulars_header: bool,
    division_iii_nbfc: bool,
    revenue: float,
    profit: float,
    interest_exp: float,
    ca: float,
    cl: float,
    inv: float,
    rec: float,
    equity: float,
    debt: float,
    ocf: float,
) -> Path:
    """Construct controlled synthetic annual reports using varied layouts, units, headers, and Ind AS terms."""
    doc = fitz.open()
    fy_end_yr = "2024" if "23-24" in fy_label else "2023"

    p0 = doc.new_page()
    p0.insert_text(
        (60, 72),
        f"{company_name}\nAnnual Report {fy_label}\nCIN: {cin}\nBSE Code: 540123\n"
        f"Sector & Operations: {sector_text}.\n"
        "Prepared in accordance with Indian Accounting Standards (Ind AS).\n"
        "Independent Auditor's Report, Balance Sheet, Statement of Profit and Loss, Cash Flow Statement.",
        fontsize=10,
    )

    p1 = doc.new_page()
    p1.insert_text(
        (60, 72),
        f"Independent Auditor's Report\nTo the Members of {company_name}\n"
        f"For the year ended March 31, {fy_end_yr}\n"
        "Opinion: In our opinion, the standalone financial statements give a true and fair view.",
        fontsize=10,
    )

    def _fmt(val_cr: float) -> str:
        scaled = val_cr * mult_from_crores
        if scaled < 0:
            return f"({abs(scaled):,.2f})"
        return f"{scaled:,.2f}"

    # Page 2: Balance Sheet with layout & terminology variations
    p2 = doc.new_page()
    basis_title = "Balance Sheet" if division_iii_nbfc else "Standalone Balance Sheet"
    p2.insert_text((50, 48), f"{basis_title} as at March 31, {fy_end_yr}\n{unit_header}", fontsize=9)
    y = 84
    if omit_particulars_header:
        # Division III style omitting 'Particulars' and using singular 'Note' + date columns
        p2.insert_text((260, y), "Note", fontsize=9)
        p2.insert_text((340, y), f"As at March 31, {fy_end_yr}", fontsize=9)
        p2.insert_text((455, y), f"As at March 31, {int(fy_end_yr) - 1}", fontsize=9)
    else:
        p2.insert_text((50, y), "Particulars", fontsize=9)
        p2.insert_text((260, y), "Notes", fontsize=9)
        p2.insert_text((350, y), f"FY {fy_label.replace('FY ', '')}", fontsize=9)
        p2.insert_text((455, y), "Prior FY", fontsize=9)
    y += 20

    if division_iii_nbfc:
        part_debt_sec = round(debt * 0.45, 2)
        part_borr_other = round(debt * 0.35, 2)
        part_sub = round(debt - part_debt_sec - part_borr_other, 2)
        total_liab_div3 = debt + 100.0
        total_assets_div3 = equity + total_liab_div3
        bs_rows = [
            ("ASSETS", "", "", ""),
            ("Financial Assets", "", "", ""),
            ("Cash and cash equivalents", "4", _fmt(ca * 0.25), _fmt(ca * 0.20)),
            ("Receivables", "5", _fmt(rec), _fmt(rec * 0.90)),
            ("Loans", "6", _fmt(ca * 0.50), _fmt(ca * 0.45)),
            ("Total financial assets", "", _fmt(ca), _fmt(ca * 0.95)),
            ("Non-financial assets", "10", _fmt(total_assets_div3 - ca), _fmt((equity + total_liab_div3) * 0.96 - ca * 0.95)),
            ("TOTAL ASSETS", "", _fmt(total_assets_div3), _fmt((equity * 0.98) + (total_liab_div3 * 0.90))),
            ("LIABILITIES AND EQUITY", "", "", ""),
            ("Financial Liabilities", "", "", ""),
            ("Debt securities", "14", _fmt(part_debt_sec), _fmt(part_debt_sec * 0.85)),
            ("Borrowings (other than debt securities)", "15", _fmt(part_borr_other), _fmt(part_borr_other * 0.85)),
            ("Subordinated liabilities", "16", _fmt(part_sub), _fmt(part_sub * 0.90)),
            ("Total financial liabilities", "", _fmt(cl), _fmt(cl * 0.90)),
            ("Total Liabilities", "", _fmt(total_liab_div3), _fmt(total_liab_div3 * 0.90)),
            ("Shareholders' funds", "19", _fmt(equity), _fmt(equity * 0.98)),
        ]
    else:
        nca_val = round((equity + debt + cl) - ca, 2)
        bs_rows = [
            ("ASSETS", "", "", ""),
            ("Non-current assets", "", "", ""),
            ("Property, Plant and Equipment", "3", _fmt(nca_val), _fmt(nca_val * 0.98)),
            ("Total non current assets", "", _fmt(nca_val), _fmt(nca_val * 0.98)),
            ("Current assets", "", "", ""),
            ("Inventories", "7", _fmt(inv), _fmt(inv * 0.9)),
            ("Trade receivables", "8", _fmt(rec), _fmt(rec * 0.9)),
            ("Cash and cash equivalents", "9", _fmt(max(ca - inv - rec, 15.0)), _fmt(max(ca - inv - rec, 15.0))),
            ("Total current assets", "", _fmt(ca), _fmt(ca * 0.95)),
            ("TOTAL ASSETS", "", _fmt(nca_val + ca), _fmt((nca_val * 0.98) + (ca * 0.95))),
            ("EQUITY AND LIABILITIES", "", "", ""),
            ("Net worth", "11", _fmt(equity), _fmt(equity * 0.98)),
            ("Non-current liabilities", "", "", ""),
            ("Borrowings", "12", _fmt(debt), _fmt(debt * 0.90)),
            ("Total non current liabilities", "", _fmt(debt), _fmt(debt * 0.90)),
            ("Current liabilities", "", "", ""),
            ("Trade payables", "15", _fmt(cl), _fmt(cl * 0.92)),
            ("Total current liabilities", "", _fmt(cl), _fmt(cl * 0.92)),
            ("Total Liabilities", "", _fmt(debt + cl), _fmt(debt * 0.90 + cl * 0.92)),
        ]

    for lbl, note, cur_v, prev_v in bs_rows:
        p2.insert_text((50, y), lbl, fontsize=8.5)
        if note:
            p2.insert_text((262, y), note, fontsize=8.5)
        if cur_v:
            p2.insert_text((350, y), cur_v, fontsize=8.5)
        if prev_v:
            p2.insert_text((455, y), prev_v, fontsize=8.5)
        y += 17

    # Page 3: P&L with terminology variations
    p3 = doc.new_page()
    p3.insert_text((50, 48), f"Statement of Profit and Loss for the year ended March 31, {fy_end_yr}\n{unit_header}", fontsize=9)
    y = 84
    if omit_particulars_header:
        p3.insert_text((260, y), "Note", fontsize=9)
        p3.insert_text((340, y), f"As at March 31, {fy_end_yr}", fontsize=9)
        p3.insert_text((455, y), f"As at March 31, {int(fy_end_yr) - 1}", fontsize=9)
    else:
        p3.insert_text((50, y), "Particulars", fontsize=9)
        p3.insert_text((260, y), "Note", fontsize=9)
        p3.insert_text((350, y), f"FY {fy_label.replace('FY ', '')}", fontsize=9)
    y += 20

    rev_lbl = "Interest earned" if "bank" in sector_text.lower() else ("Turnover" if omit_particulars_header else "Revenue from operations")
    pl_rows = [
        (rev_lbl, "20", _fmt(revenue)),
        ("Cost of materials consumed", "22", _fmt(revenue * 0.42)),
        ("Finance costs", "25", _fmt(interest_exp)),
        ("Profit before tax", "", _fmt(profit + max(10.0, profit * 0.25))),
        ("Profit for the year", "", _fmt(profit)),
    ]
    for lbl, note, val in pl_rows:
        p3.insert_text((50, y), lbl, fontsize=8.5)
        if note:
            p3.insert_text((262, y), note, fontsize=8.5)
        p3.insert_text((350, y), val, fontsize=8.5)
        y += 18

    # Page 4: Cash Flow Statement
    p4 = doc.new_page()
    p4.insert_text((50, 48), f"Cash Flow Statement for the year ended March 31, {fy_end_yr}\n{unit_header}", fontsize=9)
    y = 84
    if omit_particulars_header:
        p4.insert_text((340, y), f"As at March 31, {fy_end_yr}", fontsize=9)
    else:
        p4.insert_text((50, y), "Particulars", fontsize=9)
        p4.insert_text((350, y), f"FY {fy_label.replace('FY ', '')}", fontsize=9)
    y += 20
    cf_rows = [
        ("Net cash flow generated from operating activities", _fmt(ocf)),
        ("Net cash used in investing activities", _fmt(-45.0)),
        ("Net cash used in financing activities", _fmt(-35.0)),
    ]
    for lbl, val in cf_rows:
        p4.insert_text((50, y), lbl, fontsize=8.5)
        p4.insert_text((350, y), val, fontsize=8.5)
        y += 18

    doc.save(str(pdf_path))
    doc.close()
    return pdf_path


def test_versioned_configs_16_sectors_and_document_type_guard(isolated_env):
    client, tmp_path = isolated_env

    ver, concepts = load_financial_ontology(force_reload=True)
    assert ver.startswith("1.")
    assert len(concepts) >= 20

    # All 16+ sector profiles loaded cleanly from sector_profiles.json with historical applicability dates
    expected_16 = {
        "airline",
        "bank",
        "nbfc",
        "housing_finance",
        "core_investment_company",
        "insurance",
        "manufacturing",
        "infrastructure",
        "technology",
        "pharmaceuticals",
        "fmcg",
        "energy",
        "utilities",
        "energy_utilities",
        "real_estate",
        "conglomerates",
        "general",
    }
    assert expected_16.issubset(set(SECTOR_PROFILES.keys()))
    assert resolve_sector_profile("Core Investment Company (CIC) Reserve Bank").sector_key == "core_investment_company"
    assert resolve_sector_profile("Solar Power Grid Utilities").sector_key == "utilities"
    assert "Ind AS 116" in SECTOR_PROFILES["airline"].historical_applicability_dates

    # Hot-reload config via API without server restart or code change
    reload_res = client.post("/api/v1/sectors/reload")
    assert reload_res.status_code == 200
    assert reload_res.json()["count"] >= 16

    # Reject / flag unrelated documents vs Annual Reports
    unrelated = identify_company_metadata(
        tmp_path / "invoice.pdf",
        page_texts=["TAX INVOICE #INV-9981\nSoftware Subscription Billing Statement\nTotal payable: INR 18,400."],
    )
    assert unrelated.is_annual_report is False
    assert unrelated.document_type_label == "Non-Standard / Partial Financial Document"

    annual = identify_company_metadata(
        tmp_path / "abc_ar.pdf",
        page_texts=[
            "ABC Industries Limited\nAnnual Report FY 2023-24\nIndependent Auditor's Report\nBalance Sheet\nStatement of Profit and Loss"
        ],
    )
    assert annual.is_annual_report is True


def test_reconciliation_engine_quarantines_without_mutating_and_ml_sparse_guard():
    # 1. Reconciliation catches clipped digit on CA without altering raw normalized value
    facts = {
        "total_assets": CanonicalFinancialFact(
            "total_assets", "Total Assets", 1000.0, 1000.0, "INR", "INR Crores", "FY 2023-24", "standalone",
            "balance_sheet", 10, "bs", None, "pymupdf", 0.98
        ),
        "shareholders_equity": CanonicalFinancialFact(
            "shareholders_equity", "Total Equity", 400.0, 400.0, "INR", "INR Crores", "FY 2023-24", "standalone",
            "balance_sheet", 10, "bs", None, "pymupdf", 0.98
        ),
        "total_liabilities": CanonicalFinancialFact(
            "total_liabilities", "Total Liabilities", 600.0, 600.0, "INR", "INR Crores", "FY 2023-24", "standalone",
            "balance_sheet", 10, "bs", None, "pymupdf", 0.98
        ),
        "current_assets": CanonicalFinancialFact(
            "current_assets", "Total Current Assets", 91.86, 91.86, "INR", "INR Crores", "FY 2023-24", "standalone",
            "balance_sheet", 10, "bs", None, "rapidocr", 0.85
        ),
        "revenue": CanonicalFinancialFact(
            "revenue", "Revenue from operations", -25.0, -25.0, "INR", "INR Crores", "FY 2023-24", "standalone",
            "profit_and_loss", 11, "pl", None, "rapidocr", 0.85
        ),
    }
    decisions, quarantined, needs_rec = reconcile_financial_facts(
        facts,
        ca_components_sum=591.86,
        ca_components_fields=["inventory", "receivables"],
    )
    assert needs_rec is True
    assert "current_assets" in quarantined
    assert "revenue" in quarantined
    assert facts["current_assets"].normalized_amount == 91.86  # Never mutated!
    assert facts["current_assets"].validation_status == "quarantined"
    assert facts["total_assets"].validation_status == "verified"
    assert any(d.identity_name == "balance_sheet_equity_plus_liabilities" and d.passed for d in decisions)

    # 2. ML Integrity Guard: <5 valid ratios MUST disable fake Isolation Forest score on zero-imputed vector
    score_sparse, out_sparse, avail_sparse = compute_isolation_forest_anomaly([0.0] * 10, valid_feature_count=3)
    assert avail_sparse is False
    assert score_sparse == 0.0
    assert out_sparse is False

    # Sufficient valid ratios (>=5) enables standardized Isolation Forest scoring cleanly
    score_full, _, avail_full = compute_isolation_forest_anomaly(
        [0.45, -0.5, 1.8, -1.2, -0.6, -2.5, -1.0, 0.2, 0.1, -1.4],
        valid_feature_count=9,
    )
    assert avail_full is True
    assert score_full >= 0.0


def test_extraction_router_caching_failed_provider_and_ai_safety_gate(isolated_env, monkeypatch):
    _, tmp_path = isolated_env
    pdf_p = _build_layout_variant_pdf(
        tmp_path / "router_test.pdf",
        company_name="Router Verification Limited",
        cin="L29100MH2010PLC200101",
        sector_text="Industrial Manufacturing Plant",
        fy_label="FY 2023-24",
        unit_header="(INR in Crores)",
        mult_from_crores=1.0,
        omit_particulars_header=True,
        division_iii_nbfc=False,
        revenue=800.0,
        profit=75.0,
        interest_exp=20.0,
        ca=420.0,
        cl=210.0,
        inv=90.0,
        rec=110.0,
        equity=550.0,
        debt=260.0,
        ocf=95.0,
    )

    # 1. Optional AI Provider is strictly disabled without explicit user consent & key
    ai_prov = OptionalMultimodalAIProvider(user_authorized=False)
    assert ai_prov.is_available() is False
    ai_res = ai_prov.extract_page(pdf_p, 0)
    assert "disabled" in (ai_res.error or "").lower()

    # 2. Native + Layout providers work offline
    native_res = PyMuPDFNativeProvider().extract_page(pdf_p, 2)
    assert native_res.error is None and "TOTAL ASSETS" in native_res.text
    layout_prov = PyMuPDFLayoutProvider()
    if layout_prov.is_available():
        l_res = layout_prov.extract_page(pdf_p, 2)
        assert l_res.error is None and len(l_res.text) > 50

    # 3. ExtractionRouter SQLite Cache & Bounded Recovery (including failed provider resilience)
    router = ExtractionRouter(use_cache=True, max_recovery_attempts=2, recovery_time_budget_sec=15.0)

    def _boom_layout(*_a, **_kw):
        raise RuntimeError("Simulated provider crash")

    monkeypatch.setattr(router.layout, "extract_page", _boom_layout)
    res_first = router.recover_page_bounded(pdf_p, 2, failure_category="missing_table_borders")
    # Even if first provider fails or is skipped cleanly, bounded retry executes next provider safely!
    assert len(res_first) >= 1

    # Second identical call hits PageExtractionCache with cached=True
    res_second = router.recover_page_bounded(pdf_p, 2, failure_category="low_confidence")
    res_third = router.recover_page_bounded(pdf_p, 2, failure_category="low_confidence")
    assert len(res_third) == len(res_second)
    if res_third:
        assert res_third[0].cached is True


def test_knowledge_registry_rollback_hitl_recalculation_and_async_compare_jobs(isolated_env):
    client, tmp_path = isolated_env

    # 1. Block unverified AI promotion into Knowledge Registry
    blocked = client.post(
        "/api/v1/knowledge",
        json={
            "entry_type": "terminology_mapping",
            "pattern_key": "unverified ai guessed line",
            "target_value": "revenue",
            "source": "unverified_ai",
            "provenance_note": "Untrusted AI guess",
        },
    )
    assert blocked.status_code == 400

    # 2. Versioned human-verified entry + rollback
    v1 = client.post(
        "/api/v1/knowledge",
        json={
            "entry_type": "terminology_mapping",
            "pattern_key": "aviation operating receipts",
            "target_value": "revenue",
            "statement_type": "profit_and_loss",
            "sector_key": "airline",
            "source": "human_verified",
            "provenance_note": "Verified on Note 20",
        },
    )
    assert v1.status_code == 201
    id1 = v1.json()["id"]

    v2 = client.post(
        "/api/v1/knowledge",
        json={
            "entry_type": "terminology_mapping",
            "pattern_key": "aviation operating receipts",
            "target_value": "other_income",
            "statement_type": "profit_and_loss",
            "sector_key": "airline",
            "source": "human_verified",
            "provenance_note": "Temporary test update",
        },
    )
    assert v2.status_code == 201
    assert v2.json()["version"] == 2
    assert v2.json()["parent_version_id"] == id1

    rb = client.post(f"/api/v1/knowledge/{v2.json()['id']}/rollback")
    assert rb.status_code == 200
    assert rb.json()["target_value"] == "revenue"
    assert rb.json()["is_active"] is True

    # Verify ontology_loader applies verified learned mapping!
    mapped, role = match_concept_from_ontology(
        "aviation operating receipts",
        "profit_and_loss",
        "",
        extra_mappings={"aviation operating receipts": "revenue"},
    )
    assert mapped == "revenue" and role == "learned"

    # 3. Upload two multi-layout synthetic PDFs -> run compare-async -> cancel/retry/complete -> HITL unit override + recalculate
    prev_pdf = _build_layout_variant_pdf(
        tmp_path / "hitl_prev.pdf",
        company_name="Delta Chemicals India Limited",
        cin="L24100GJ2005PLC045111",
        sector_text="Specialty Chemicals Manufacturing Plant",
        fy_label="FY 2022-23",
        unit_header="(All amounts in INR Lakhs)",
        mult_from_crores=100.0,
        omit_particulars_header=True,
        division_iii_nbfc=False,
        revenue=600.0,
        profit=60.0,
        interest_exp=15.0,
        ca=300.0,
        cl=150.0,
        inv=60.0,
        rec=90.0,
        equity=450.0,
        debt=200.0,
        ocf=75.0,
    )
    curr_pdf = _build_layout_variant_pdf(
        tmp_path / "hitl_curr.pdf",
        company_name="Delta Chemicals India Limited",
        cin="L24100GJ2005PLC045111",
        sector_text="Specialty Chemicals Manufacturing Plant",
        fy_label="FY 2023-24",
        unit_header="(All amounts in INR Lakhs)",
        mult_from_crores=100.0,
        omit_particulars_header=True,
        division_iii_nbfc=False,
        revenue=640.0,
        profit=32.0,
        interest_exp=28.0,
        ca=240.0,
        cl=200.0,
        inv=70.0,
        rec=110.0,
        equity=465.0,
        debt=310.0,
        ocf=42.0,
    )

    rep_ids = []
    cid = None
    for fy, p in (("FY 2022-23", prev_pdf), ("FY 2023-24", curr_pdf)):
        with p.open("rb") as f:
            up = client.post(
                "/api/v1/reports/upload-async",
                data={"fiscal_year": fy, "auto_create_company": "true"},
                files={"file": (p.name, f, "application/pdf")},
            )
        assert up.status_code == 202
        jid_up = up.json()["id"]
        job_up = None
        for _ in range(40):
            job_up = client.get(f"/api/v1/upload-jobs/{jid_up}").json()
            if job_up["status"] in {"completed", "failed"}:
                break
            time.sleep(0.1)
        assert job_up["status"] == "completed", job_up.get("error_message")
        cid = job_up["company_id"]
        rep_ids.append(job_up["report_id"])

    job_res = client.post(
        "/api/v1/analyses/compare-async",
        json={"company_id": cid, "previous_report_id": rep_ids[0], "current_report_id": rep_ids[1]},
    )
    assert job_res.status_code == 202
    jid = job_res.json()["id"]

    job_done = None
    for _ in range(40):
        job_done = client.get(f"/api/v1/compare-jobs/{jid}").json()
        if job_done["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.1)
    assert job_done["status"] == "completed", job_done.get("error_message")
    aid = job_done["analysis_run_id"]
    detail = client.get(f"/api/v1/analyses/{aid}").json()

    # Completed jobs reject retry cleanly with 400 (immutable completed trace)
    bad_retry = client.post(f"/api/v1/compare-jobs/{jid}/retry")
    assert bad_retry.status_code == 400

    # Verify cancel -> retry lifecycle cleanly on a fresh async job
    from app.database import session as db_session
    from app.models.db_models import ComparisonJob

    with db_session.SessionLocal() as db:
        cj = ComparisonJob(
            company_id=cid,
            previous_report_id=rep_ids[0],
            current_report_id=rep_ids[1],
            status="queued",
            progress_pct=5,
            stage_message="Queued for test cancel",
        )
        db.add(cj)
        db.commit()
        db.refresh(cj)
        cj_id = cj.id

    cancel_res = client.post(f"/api/v1/compare-jobs/{cj_id}/cancel")
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    retry_res = client.post(f"/api/v1/compare-jobs/{cj_id}/retry")
    assert retry_res.status_code == 200
    retried_job = retry_res.json()
    for _ in range(40):
        retried_job = client.get(f"/api/v1/compare-jobs/{cj_id}").json()
        if retried_job["status"] in {"completed", "failed", "cancelled"}:
            break
        time.sleep(0.1)
    assert retried_job["status"] == "completed", retried_job.get("error_message")
    aid = retried_job["analysis_run_id"]
    detail = client.get(f"/api/v1/analyses/{aid}").json()

    # Apply HITL correction on current_assets & promote to registry -> recalculate ratios!
    ca_items = [li for li in detail["line_items"] if li["canonical_field"] == "current_assets" and li["fiscal_year"] == "FY 2023-24"]
    assert len(ca_items) == 1
    ca_id = ca_items[0]["id"]
    corr = client.patch(
        f"/api/v1/line-items/{ca_id}/correct",
        json={
            "adjusted_amount_crores": 300.0,
            "analyst_note": "Verified against signed balance sheet schedule.",
            "corrected_unit": "lakhs",
            "corrected_canonical_field": "current_assets",
            "corrected_reporting_scope": "standalone",
            "save_to_knowledge_registry": True,
        },
    )
    assert corr.status_code == 200
    assert corr.json()["analyst_adjusted_amount_crores"] == 300.0
    assert corr.json()["normalized_amount_crores"] == pytest.approx(240.0, abs=0.05)  # Original preserved!

    recalc = client.post(f"/api/v1/analyses/{aid}/recalculate")
    assert recalc.status_code == 200
    by_metric = {m["metric_name"]: m for m in recalc.json()["metrics"]}
    # Current ratio should now reflect 300.0 / 200.0 = 1.50!
    assert by_metric["Current Ratio"]["current_value"] == pytest.approx(1.50, abs=0.02)


def test_unseen_synthetic_multi_layout_benchmark_across_16_sectors(tmp_path):
    """Controlled synthetic multi-layout generalization test across 16 sectors & mixed headers/units/Division III terms."""
    scenarios = [
        ("Apex Air Cargo Ltd", "Commercial Aviation / Airlines", True, "(Amounts in INR Lakhs)", 100.0, False),
        ("National Horizon Bank Ltd", "Scheduled Commercial Bank RBI BASEL III", False, "(INR Millions)", 10.0, True),
        ("Metro Finvest NBFC Ltd", "Non-Banking Financial Company RBI Scale Based", True, "(Amounts in INR Lakhs)", 100.0, True),
        ("Sundaram Griha HFC Ltd", "Housing Finance Company NHB HFC", True, "(INR in Crores)", 1.0, True),
        ("Vanguard Core Holdings CIC", "Core Investment Company CIC Holding", True, "(Amounts in INR Lakhs)", 100.0, True),
        ("Bharati General Assurance", "General Insurance IRDAI", False, "(INR in Crores)", 1.0, False),
        ("Precision Forgings Ltd", "Steel & Auto Components Manufacturing", True, "(Amounts in INR Millions)", 10.0, False),
        ("Deccan Highway EPC Ltd", "Infrastructure Construction & Toll Roads", False, "(INR Lakhs)", 100.0, False),
        ("CloudMatrix Systems Ltd", "IT Services & Enterprise Software", True, "(INR Millions)", 10.0, False),
        ("BioCure Remedies Ltd", "Pharmaceuticals API USFDA", False, "(INR Crores)", 1.0, False),
        ("Surya Consumer Foods Ltd", "FMCG Packaged Foods & Beverages", True, "(Amounts in INR Lakhs)", 100.0, False),
        ("Western PetroRefinery Ltd", "Oil Refining Upstream Petroleum Energy", False, "(INR Crores)", 1.0, False),
        ("State Grid Discom Ltd", "Power Transmission Grid Utilities CERC", True, "(Amounts in INR Millions)", 10.0, False),
        ("Skyline Urban Realty Ltd", "Real Estate & Residential Township RERA", False, "(INR Lakhs)", 100.0, False),
        ("Bharat Multi-Segment Group", "Diversified Multi-Segment Conglomerate", True, "(INR Crores)", 1.0, False),
        ("Miscellaneous Trading Co", "General Trading Services Enterprise", False, "(INR Lakhs)", 100.0, False),
    ]

    exact_num_matches = 0
    total_num_expected = 0
    ratio_matches = 0
    total_ratio_expected = 0

    for idx, (co, sec_txt, omit_part, unit_hdr, mult, div3) in enumerate(scenarios):
        pdf = _build_layout_variant_pdf(
            tmp_path / f"unseen_{idx}.pdf",
            company_name=co,
            cin=f"L99999MH2015PLC{100000 + idx}",
            sector_text=sec_txt,
            fy_label="FY 2023-24",
            unit_header=unit_hdr,
            mult_from_crores=mult,
            omit_particulars_header=omit_part,
            division_iii_nbfc=div3,
            revenue=1000.0,
            profit=120.0,
            interest_exp=30.0,
            ca=450.0,
            cl=225.0,
            inv=75.0,
            rec=125.0,
            equity=600.0,
            debt=300.0,
            ocf=140.0,
        )
        bundle = extract_structured_financials_from_pdf(pdf, company_name=co, fiscal_year="FY 2023-24")
        expected = {
            "revenue": 1000.0,
            "net_profit": 120.0,
            "interest_expense": 30.0,
            "shareholders_equity": 600.0,
            "total_debt": 300.0,
            "operating_cash_flow": 140.0,
        }
        if not div3:
            expected.update({"current_assets": 450.0, "current_liabilities": 225.0, "receivables": 125.0, "inventory": 75.0})

        for k, exp_v in expected.items():
            total_num_expected += 1
            item = bundle.items.get(k)
            if item is not None and abs(item.normalized_amount_crores - exp_v) <= max(0.5, exp_v * 0.01):
                exact_num_matches += 1

        # Verify Debt-to-Equity (300/600 = 0.50) & Net Profit Margin (12.0%) where applicable
        _, metrics, _, _ = analyze_financial_ratios(
            {},
            {},
            prev_pdf_path=pdf,
            curr_pdf_path=pdf,
            company_name=co,
            prev_fiscal_year="FY 2023-24",
            curr_fiscal_year="FY 2023-24",
            sector_name=sec_txt,
        )
        m_map = {m.metric_name: m for m in metrics}
        npm = m_map.get("Net Profit Margin")
        if npm and npm.status != "not_applicable":
            total_ratio_expected += 1
            if npm.current_value is not None and abs(npm.current_value - 12.0) <= 0.25:
                ratio_matches += 1
        dte = m_map.get("Debt-to-Equity Ratio")
        if dte and dte.status != "not_applicable":
            total_ratio_expected += 1
            if dte.current_value is not None and abs(dte.current_value - 0.5) <= 0.03:
                ratio_matches += 1

    num_acc = exact_num_matches / max(total_num_expected, 1)
    rat_acc = ratio_matches / max(total_ratio_expected, 1)
    assert num_acc >= 0.95, f"Synthetic unseen numerical accuracy {num_acc:.2%} < 95%"
    assert rat_acc >= 0.95, f"Synthetic unseen ratio accuracy {rat_acc:.2%} < 95%"


def test_permanent_decoder_lacs_split_pages_wrapped_dates_semantic_and_headerless(tmp_path):
    """Verify permanent decoders: (Rs. in Lacs), split 2-page statements, short dates (31.03.24), wrapped labels, headerless fallback, and semantic ontology."""
    from app.services.financial_extractor import detect_unit

    assert detect_unit("All amounts in Rs. in Lacs unless stated") == ("INR Lakhs", 0.01)
    assert detect_unit("(INR in '000)") == ("INR Thousands", 0.0001)
    assert detect_unit("(Rs. in Crs.)") == ("INR Crores", 1.0)

    # Semantic candidate fallback on unfamiliar phrasing without touching source code
    canon_sem, role_sem = match_concept_from_ontology(
        "amounts receivable from trade customers and debtors",
        "balance_sheet",
        "current_assets",
    )
    assert canon_sem == "receivables" and role_sem == "semantic_candidate"

    doc = fitz.open()
    p0 = doc.new_page()
    p0.insert_text((60, 72), "Kaveri Precision Ltd\nAnnual Report FY 2023-24\nBalance Sheet\nProfit & Loss", fontsize=10)

    # Page 1 (Assets only): uses (Rs. in Lacs), running header lines 1-5, short date columns 31.03.24 | 31.03.23
    p1 = doc.new_page()
    p1.insert_text((50, 30), "Kaveri Precision Ltd - Annual Report 2024\nFinancial Section\nStandalone Financial Statements\nStandalone Balance Sheet as at 31st March 2024\n(Rs. in Lacs)", fontsize=8.5)
    p1.insert_text((250, 105), "Sch", fontsize=8.5)
    p1.insert_text((350, 105), "31.03.24", fontsize=8.5)
    p1.insert_text((450, 105), "31.03.23", fontsize=8.5)
    rows_p1 = [
        ("Non-current assets", "", "", ""),
        ("Total non current assets", "", "40,000.00", "38,000.00"),
        ("Current assets", "", "", ""),
        ("Inventories", "5", "5,000.00", "4,500.00"),
        ("Trade receivables", "6", "8,000.00", "7,000.00"),
        ("Cash and cash equivalents", "7", "2,000.00", "1,500.00"),
        ("Total current assets", "", "15,000.00", "13,000.00"),
        ("Total Assets", "", "55,000.00", "51,000.00"),
    ]
    y = 128
    for lbl, sch, c1, c2 in rows_p1:
        p1.insert_text((50, y), lbl, fontsize=8.5)
        if sch:
            p1.insert_text((255, y), sch, fontsize=8.5)
        if c1:
            p1.insert_text((350, y), c1, fontsize=8.5)
            p1.insert_text((450, y), c2, fontsize=8.5)
        y += 18

    # Page 2 (Balance Sheet Continuation Page WITHOUT repeating 'Balance Sheet' heading!)
    p2 = doc.new_page()
    p2.insert_text((50, 40), "(Rs. in Lacs)", fontsize=8.5)
    p2.insert_text((350, 68), "31-Mar-24", fontsize=8.5)
    p2.insert_text((450, 68), "31-Mar-23", fontsize=8.5)
    rows_p2 = [
        ("EQUITY AND LIABILITIES", "", ""),
        ("Capital and reserves", "35,000.00", "33,000.00"),
        ("Non-current liabilities", "", ""),
        ("Long-term borrowings", "12,000.00", "11,000.00"),
        ("Total non current liabilities", "12,000.00", "11,000.00"),
        ("Current liabilities", "", ""),
        ("Total current liabilities", "8,000.00", "7,000.00"),
        ("Total liabilities", "20,000.00", "18,000.00"),
    ]
    y = 90
    for lbl, c1, c2 in rows_p2:
        p2.insert_text((50, y), lbl, fontsize=8.5)
        if c1:
            p2.insert_text((350, y), c1, fontsize=8.5)
            p2.insert_text((450, y), c2, fontsize=8.5)
        y += 18

    # Page 3: Profit & Loss with '&' and headerless numeric geometry (no FY/date header row at all!)
    p3 = doc.new_page()
    p3.insert_text((50, 40), "Statement of Profit & Loss for the year ended 31st March 2024\n(Rs. in Lacs)", fontsize=9)
    rows_p3 = [
        ("Revenue from sale of products and services", "82,000.00", "75,000.00"),
        ("Finance costs", "1,400.00", "1,100.00"),
        ("Profit before tax", "9,500.00", "8,800.00"),
        ("Profit after tax", "7,100.00", "6,600.00"),
    ]
    y = 90
    for lbl, c1, c2 in rows_p3:
        p3.insert_text((50, y), lbl, fontsize=8.5)
        p3.insert_text((350, y), c1, fontsize=8.5)
        p3.insert_text((450, y), c2, fontsize=8.5)
        y += 18

    # Page 4: Cash Flow Statement with 2-line WRAPPED label ("Net cash flows generated from\noperating activities")
    p4 = doc.new_page()
    p4.insert_text((50, 40), "Statement of Cash Flows for the year ended 31st March 2024\n(Rs. in Lacs)", fontsize=9)
    p4.insert_text((350, 68), "FY24", fontsize=8.5)
    p4.insert_text((50, 92), "Net cash flows generated from", fontsize=8.5)
    p4.insert_text((50, 106), "operating activities", fontsize=8.5)
    p4.insert_text((350, 106), "9,400.00", fontsize=8.5)
    p4.insert_text((50, 128), "Net cash used in financing activities", fontsize=8.5)
    p4.insert_text((350, 128), "(2,100.00)", fontsize=8.5)

    pdf_path = tmp_path / "adversarial_unseen.pdf"
    doc.save(str(pdf_path))
    doc.close()

    bundle = extract_structured_financials_from_pdf(pdf_path, company_name="Kaveri Precision Ltd", fiscal_year="FY 2023-24")
    assert bundle.items["current_assets"].normalized_amount_crores == pytest.approx(150.0, abs=0.1)
    assert bundle.items["shareholders_equity"].normalized_amount_crores == pytest.approx(350.0, abs=0.1)
    assert bundle.items["total_debt"].normalized_amount_crores == pytest.approx(120.0, abs=0.1)
    assert bundle.items["revenue"].normalized_amount_crores == pytest.approx(820.0, abs=0.1)
    assert bundle.items["net_profit"].normalized_amount_crores == pytest.approx(71.0, abs=0.1)
    assert bundle.items["operating_cash_flow"].normalized_amount_crores == pytest.approx(94.0, abs=0.1)


def test_cid_font_corruption_and_rotated_scan_recovery(tmp_path):
    """Verify broken CID-encoded pure-vector text triggers OCR and 90-deg rotated scans auto-orient cleanly."""
    from PIL import Image
    from app.services.document_intelligence import classify_page_content, ocr_pdf_page_hybrid

    # 1. CID glyphs with zero images still classify as needing OCR recovery
    cid_text = "(cid:12)(cid:45)(cid:78)(cid:91) Balance Sheet (cid:22)(cid:31)(cid:44)(cid:19)"
    cls = classify_page_content(1, cid_text, image_count=0)
    assert cls.should_run_ocr is True
    assert cls.page_type == "low_quality_ocr_scan"

    # 2. Create a 90-degree rotated scanned PDF and confirm ocr_pdf_page_hybrid auto-rotates & recovers text
    tmp_doc = fitz.open()
    pg = tmp_doc.new_page(width=595, height=842)
    pg.insert_text((60, 80), "Balance Sheet as at March 31, 2024", fontsize=14)
    pg.insert_text((60, 120), "Total Assets    12,500.00", fontsize=12)
    pix = pg.get_pixmap(dpi=180)
    tmp_doc.close()

    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    rot_img = img.rotate(-90, expand=True)
    rot_png = tmp_path / "rot90.png"
    rot_img.save(str(rot_png))

    rot_pdf = tmp_path / "rotated_scan.pdf"
    rdoc = fitz.open()
    rpg = rdoc.new_page(width=842, height=595)
    rpg.insert_image(fitz.Rect(0, 0, 842, 595), filename=str(rot_png))
    rdoc.save(str(rot_pdf))
    rdoc.close()

    _, txt, _, _ = ocr_pdf_page_hybrid(rot_pdf, 0, dpi=220, mode="deskew_300dpi")
    assert "balance" in txt.lower() or "assets" in txt.lower() or "12,500" in txt

