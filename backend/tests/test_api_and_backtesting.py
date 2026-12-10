"""Integration tests for FastAPI endpoints, PDF security validation, and historical backtesting."""

from pathlib import Path
from app.services.sample_generator import generate_demo_report_pair


def test_health_and_pdf_security_validation(isolated_env):
    client, tmp_path = isolated_env
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"

    # Create company
    comp = client.post(
        "/api/v1/companies",
        json={"name": "Test Corp Ltd.", "sector": "Manufacturing", "nse_symbol": "TESTCORP"},
    )
    assert comp.status_code == 201
    comp_id = comp.json()["id"]

    # Reject non-PDF payload disguised with .pdf extension
    bad_upload = client.post(
        "/api/v1/reports/upload",
        data={"company_id": str(comp_id), "fiscal_year": "FY 2018-19"},
        files={"file": ("evil.pdf", b"<html><script>alert(1)</script></html>", "application/pdf")},
    )
    assert bad_upload.status_code == 400
    assert "Invalid PDF" in bad_upload.json()["detail"]

    # Upload real PDF and verify duplicate hash rejection
    paths = generate_demo_report_pair(tmp_path)
    pdf_bytes = paths["stressed_prev"].read_bytes()

    ok_upload = client.post(
        "/api/v1/reports/upload",
        data={"company_id": str(comp_id), "fiscal_year": "FY 2017-18"},
        files={"file": ("../../etc/passwd.pdf", pdf_bytes, "application/pdf")},
    )
    assert ok_upload.status_code == 201
    assert ok_upload.json()["page_count"] >= 8
    assert ".." not in ok_upload.json()["file_name"]

    dup_upload = client.post(
        "/api/v1/reports/upload",
        data={"company_id": str(comp_id), "fiscal_year": "FY 2017-18"},
        files={"file": ("dup.pdf", pdf_bytes, "application/pdf")},
    )
    assert dup_upload.status_code == 409
    dup_detail = dup_upload.json()["detail"]
    assert dup_detail["code"] == "DUPLICATE_PDF"
    assert dup_detail["existing_report_id"] == ok_upload.json()["id"]
    assert dup_detail["existing_company_id"] == comp_id

    # Reassign report to another company and reuse it in a comparison without re-uploading
    other_comp = client.post(
        "/api/v1/companies",
        json={"name": "Horizon Housing Finance Ltd.", "sector": "Housing Finance"},
    )
    assert other_comp.status_code == 201
    other_id = other_comp.json()["id"]

    # Reassigning to an entity whose name isn't matched when Horizon IS in the PDF works cleanly:
    reassign = client.patch(
        f"/api/v1/reports/{ok_upload.json()['id']}/company",
        json={"company_id": other_id},
    )
    assert reassign.status_code == 200
    assert reassign.json()["company_id"] == other_id

    # Upload second year for Horizon and compare by reusing the reassigned report ID
    curr_bytes = paths["stressed_curr"].read_bytes()
    curr_upload = client.post(
        "/api/v1/reports/upload",
        data={"company_id": str(other_id), "fiscal_year": "FY 2018-19"},
        files={"file": ("horizon_fy19.pdf", curr_bytes, "application/pdf")},
    )
    assert curr_upload.status_code == 201

    reused_cmp = client.post(
        "/api/v1/analyses/compare",
        json={
            "company_id": other_id,
            "previous_report_id": ok_upload.json()["id"],
            "current_report_id": curr_upload.json()["id"],
        },
    )
    assert reused_cmp.status_code == 201
    assert reused_cmp.json()["overall_score"] >= 45.0


def test_seed_demo_and_compare_end_to_end(isolated_env):
    client, _ = isolated_env
    seed = client.post("/api/v1/demo/seed")
    assert seed.status_code == 200
    run_ids = seed.json()["analysis_run_ids"]
    assert len(run_ids) == 2

    dash = client.get("/api/v1/dashboard")
    assert dash.status_code == 200
    dash_data = dash.json()
    assert dash_data["total_companies"] == 2
    assert dash_data["total_reports"] == 4
    assert dash_data["total_analyses"] == 2

    stressed = client.get(f"/api/v1/analyses/{run_ids[0]}").json()
    healthy = client.get(f"/api/v1/analyses/{run_ids[1]}").json()
    assert stressed["overall_score"] > healthy["overall_score"]
    assert stressed["overall_score"] >= 45.0
    assert healthy["overall_score"] < 25.0
    assert len(stressed["flags"]) > 0
    assert all(f["page_number"] is not None or f["previous_page_number"] is not None for f in stressed["flags"])

    # Verify all 6 forensic modules fired on stressed demo and report detail endpoints work
    cats = stressed["category_scores_json"]
    for cat_key in (
        "auditor_concerns",
        "related_party",
        "accounting_policies",
        "contingent_liabilities",
        "financial_language",
        "financial_ratios",
    ):
        assert cats[cat_key] > 0.0, f"Expected {cat_key} > 0 on stressed demo"

    rep_detail = client.get(f"/api/v1/reports/{stressed['current_report_id']}")
    assert rep_detail.status_code == 200
    assert len(rep_detail.json()["sections"]) >= 7

    # Evidence Viewer: verify page image rendering & auditable analyst correction endpoint
    assert len(stressed["line_items"]) > 0
    li = stressed["line_items"][0]
    rep_id = stressed["previous_report_id"] if li["fiscal_year"] == stressed["previous_fiscal_year"] else stressed["current_report_id"]
    img_res = client.get(f"/api/v1/reports/{rep_id}/pages/{li['pdf_page_number']}/image?x0=50&y0=50&x1=200&y1=80")
    assert img_res.status_code == 200
    assert img_res.headers["content-type"] == "image/png"
    assert img_res.content[:4] == b"\x89PNG"

    corr_res = client.patch(
        f"/api/v1/line-items/{li['id']}/correct",
        json={"adjusted_amount_crores": 1234.56, "analyst_note": "Manual verification against original filing page"},
    )
    assert corr_res.status_code == 200
    corr_data = corr_res.json()
    assert corr_data["normalized_amount_crores"] == li["normalized_amount_crores"]  # Original immutable
    assert corr_data["analyst_adjusted_amount_crores"] == 1234.56
    assert len(corr_data["correction_history_json"]) == 1

    # Cross-company comparison must be rejected
    bad_cmp = client.post(
        "/api/v1/analyses/compare",
        json={
            "company_id": stressed["company_id"],
            "previous_report_id": stressed["previous_report_id"],
            "current_report_id": healthy["current_report_id"],
        },
    )
    assert bad_cmp.status_code == 400


def test_backtesting_endpoint(isolated_env):
    client, _ = isolated_env
    res = client.get("/api/v1/backtesting/run")
    assert res.status_code == 200
    data = res.json()
    assert data["distressed_count"] == 4
    assert data["healthy_peer_count"] == 6
    assert data["model_ablation"]["combined_model"]["recall"] >= 0.75
    assert "statistical_caveat" in data
