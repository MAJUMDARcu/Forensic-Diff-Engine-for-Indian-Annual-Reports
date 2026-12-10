"""Tests for PDF extraction, quality gates, TOC filtering, and section classification."""

from pathlib import Path
import pymupdf as fitz

from app.services.pdf_extractor import extract_pdf_document
from app.services.section_classifier import classify_sections
from app.services.sample_generator import generate_demo_report_pair
from app.services.text_comparator import compare_section_texts


def test_extract_and_classify_demo_pdf(tmp_path: Path):
    paths = generate_demo_report_pair(tmp_path)
    result = extract_pdf_document(paths["stressed_curr"])

    assert result.page_count >= 8
    assert result.extraction_quality_score >= 0.75
    assert result.statement_scope == "consolidated"

    sections = classify_sections(result.pages)
    sec_types = {s.section_type for s in sections}
    assert "independent_auditors_report" in sec_types
    assert "md_and_a" in sec_types
    assert "balance_sheet" in sec_types
    assert "profit_and_loss" in sec_types
    assert "cash_flow" in sec_types
    assert "accounting_policies" in sec_types
    assert "related_party_transactions" in sec_types
    assert "contingent_liabilities" in sec_types


def test_low_quality_image_only_pdf_flagged_not_misread(tmp_path: Path):
    """Ensure a blank/image-only PDF produces low quality score and suppresses diff penalties."""
    pdf_path = tmp_path / "blank_scanned.pdf"
    doc = fitz.open()
    doc.new_page()  # Empty page simulating image-only scan without OCR
    doc.new_page()
    doc.save(str(pdf_path))
    doc.close()

    ext = extract_pdf_document(pdf_path)
    assert ext.page_count == 2
    assert ext.is_scanned is True
    assert ext.extraction_quality_score < 0.45

    diff = compare_section_texts(
        section_type="md_and_a",
        title="Management Discussion and Analysis",
        prev_text="[Page 1]\nManagement reported stable cash flows and liquidity.",
        curr_text="[Page 1]\n",
        prev_start_page=1,
        prev_end_page=1,
        curr_start_page=1,
        curr_end_page=1,
        prev_quality=0.95,
        curr_quality=ext.extraction_quality_score,
        min_quality=0.45,
    )
    assert diff.extraction_reliable is False
    assert diff.removed_sentences == []


def test_toc_page_ignored_by_section_classifier():
    from app.services.pdf_extractor import PageExtraction

    toc_page = PageExtraction(
        page_number=2,
        text=(
            "Table of Contents\n"
            "Independent Auditor's Report .............. 45\n"
            "Management Discussion and Analysis ........ 12\n"
            "Balance Sheet ............................. 58\n"
            "Cash Flow Statement ....................... 62\n"
        ),
        char_count=200,
        extraction_quality=0.95,
    )
    body_page = PageExtraction(
        page_number=45,
        text="Independent Auditor's Report\nTo the Members of Example Ltd.\nIn our opinion the statements are fair.",
        char_count=120,
        extraction_quality=0.95,
    )
    sections = classify_sections([toc_page, body_page])
    aud = [s for s in sections if s.section_type == "independent_auditors_report"]
    assert len(aud) == 1
    assert aud[0].start_page == 45


def test_newline_toc_page_ignored_by_section_classifier():
    from app.services.pdf_extractor import PageExtraction

    newline_toc = PageExtraction(
        page_number=4,
        text=(
            "1\nContents\nLetter from the Chairman\n02\nCorporate Information\n05\n"
            "Management Discussion and Analysis\n49\nReport on Corporate Governance\n53\n"
            "Auditors' Report\n81\nBalance Sheet\n88\nStatement of Profit and Loss\n89\n"
            "Cash Flow Statement\n90\nNotes to the Financial Statements\n93\n"
        ),
        char_count=260,
        extraction_quality=0.98,
    )
    mda_page = PageExtraction(
        page_number=52,
        text="Management Discussion and Analysis\nIndian aviation passenger growth remained strong.",
        char_count=110,
        extraction_quality=0.98,
    )
    sections = classify_sections([newline_toc, mda_page])
    assert len(sections) == 1
    assert sections[0].section_type == "md_and_a"
    assert sections[0].start_page == 52
