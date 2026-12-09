"""Generate clearly labeled multi-page demonstration Indian Annual Report PDFs for testing & demo."""

from pathlib import Path
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.lib import colors


def _build_pdf(output_path: Path, title: str, subtitle: str, sections: list[dict]) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    doc = SimpleDocTemplate(str(output_path), pagesize=A4, title=title)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{title}</b>", styles["Title"]),
        Spacer(1, 12),
        Paragraph(subtitle, styles["Heading2"]),
        Spacer(1, 12),
        Paragraph(
            "<i>DEMONSTRATION SAMPLE DOCUMENT: Synthetic annual report excerpt formatted to match Indian Schedule III / Ind AS structure for reproducible testing.</i>",
            styles["Normal"],
        ),
        PageBreak(),
    ]

    for sec in sections:
        story.append(Paragraph(f"<b>{sec['heading']}</b>", styles["Heading1"]))
        story.append(Spacer(1, 10))
        for para in sec.get("paragraphs", []):
            story.append(Paragraph(para, styles["Normal"]))
            story.append(Spacer(1, 8))
        for tbl_data in sec.get("tables", []):
            t = Table(tbl_data, repeatRows=1)
            t.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(t)
            story.append(Spacer(1, 12))
        story.append(PageBreak())

    doc.build(story)
    return output_path


def generate_demo_report_pair(base_dir: Path) -> dict[str, Path]:
    """Generate two pairs of sample PDFs: (1) Stressed NBFC Demo vs (2) Healthy Peer Demo."""
    stressed_prev = _build_pdf(
        base_dir / "Sample_Stressed_HousingFin_FY2017_18.pdf",
        "DEMO: Horizon Housing Finance Ltd. — Annual Report FY 2017-18",
        "Demonstration Pre-Distress Baseline Report (Clearly Labeled Sample Data)",
        [
            {
                "heading": "Independent Auditor's Report",
                "paragraphs": [
                    "Report on the Consolidated Financial Statements for the year ended March 31, 2018.",
                    "In our opinion and to the best of our information, the consolidated financial statements give a true and fair view in conformity with Ind AS.",
                    "Key Audit Matters: Impairment assessment of housing loan portfolio under expected credit loss model.",
                ],
            },
            {
                "heading": "Management Discussion and Analysis",
                "paragraphs": [
                    "The company maintained steady disbursement growth during FY 2017-18 supported by diversified bank lines and non-convertible debentures.",
                    "Liquidity buffers remained adequate to meet scheduled repayments without delays.",
                ],
            },
            {
                "heading": "Consolidated Balance Sheet as at March 31, 2018",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2017-18", "FY 2016-17"],
                        ["Total Current Assets", "18500.00", "15200.00"],
                        ["Cash and cash equivalents", "3200.00", "2800.00"],
                        ["Trade receivables", "1450.00", "1200.00"],
                        ["Inventories", "150.00", "140.00"],
                        ["Total Current Liabilities", "12400.00", "10500.00"],
                        ["Total Borrowings", "68000.00", "56000.00"],
                        ["Total Equity", "14200.00", "12800.00"],
                    ]
                ],
            },
            {
                "heading": "Statement of Profit and Loss for the year ended March 31, 2018",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2017-18", "FY 2016-17"],
                        ["Revenue from operations", "10400.00", "8900.00"],
                        ["Profit before finance costs and tax", "6400.00", "5400.00"],
                        ["Finance costs", "4600.00", "3900.00"],
                        ["Profit for the year", "1220.00", "1010.00"],
                    ]
                ],
            },
            {
                "heading": "Cash Flow Statement for the year ended March 31, 2018",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2017-18", "FY 2016-17"],
                        ["Net cash generated from operating activities", "980.00", "860.00"],
                    ]
                ],
            },
            {
                "heading": "Significant Accounting Policies",
                "paragraphs": [
                    "Revenue recognition: Interest income is recognized using the effective interest rate method under Ind AS 109.",
                    "Depreciation on property and equipment is provided on straight-line method over estimated useful lives of 10 years.",
                ],
            },
            {
                "heading": "Related Party Transactions",
                "paragraphs": [
                    "Loans and advances given to associate companies and promoter group entities stood at INR 1,450.00 crore as at March 31, 2018.",
                    "Corporate guarantees issued on behalf of subsidiaries amounted to INR 620.00 crore.",
                ],
            },
            {
                "heading": "Contingent Liabilities and Commitments",
                "paragraphs": [
                    "Total contingent liabilities toward income tax disputes and legal claims stood at INR 410.00 crore as at March 31, 2018.",
                ],
            },
        ],
    )

    stressed_curr = _build_pdf(
        base_dir / "Sample_Stressed_HousingFin_FY2018_19.pdf",
        "DEMO: Horizon Housing Finance Ltd. — Annual Report FY 2018-19",
        "Demonstration Escalated-Risk Report (Clearly Labeled Sample Data)",
        [
            {
                "heading": "Independent Auditor's Report",
                "paragraphs": [
                    "Report on the Consolidated Financial Statements for the year ended March 31, 2019.",
                    "Basis for Qualified Opinion: We were unable to obtain sufficient appropriate audit evidence regarding recoverability of inter-corporate deposits aggregating INR 4,200 crore.",
                    "Material Uncertainty Related to Going Concern: The company experienced severe liquidity stress and asset-liability mismatch, casting substantial doubt on the company's ability to continue as a going concern.",
                    "Emphasis of Matter: We draw attention to Note 42 regarding ongoing regulatory inspection by the NHB and RBI.",
                    "Internal Financial Controls were not operating effectively with respect to credit appraisal of loans to promoter-linked entities.",
                ],
            },
            {
                "heading": "Management Discussion and Analysis",
                "paragraphs": [
                    "During FY 2018-19, short-term funding constraints and commercial paper market freeze led to severe liquidity stress and asset-liability mismatch.",
                    "The company experienced delayed payments in servicing interest on non-convertible debentures resulting in rating downgrade and debt restructuring discussions with lenders.",
                    "A forensic audit was initiated following regulatory inspection observations.",
                ],
            },
            {
                "heading": "Consolidated Balance Sheet as at March 31, 2019",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2018-19", "FY 2017-18"],
                        ["Total Current Assets", "14100.00", "18500.00"],
                        ["Cash and cash equivalents", "820.00", "3200.00"],
                        ["Trade receivables", "2950.00", "1450.00"],
                        ["Inventories", "180.00", "150.00"],
                        ["Total Current Liabilities", "21800.00", "12400.00"],
                        ["Total Borrowings", "84500.00", "68000.00"],
                        ["Total Equity", "10600.00", "14200.00"],
                    ]
                ],
            },
            {
                "heading": "Statement of Profit and Loss for the year ended March 31, 2019",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2018-19", "FY 2017-18"],
                        ["Revenue from operations", "9800.00", "10400.00"],
                        ["Profit before finance costs and tax", "4100.00", "6400.00"],
                        ["Finance costs", "5450.00", "4600.00"],
                        ["Profit for the year", "-1050.00", "1220.00"],
                    ]
                ],
            },
            {
                "heading": "Cash Flow Statement for the year ended March 31, 2019",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2018-19", "FY 2017-18"],
                        ["Net cash used in operating activities", "-2450.00", "980.00"],
                    ]
                ],
            },
            {
                "heading": "Significant Accounting Policies",
                "paragraphs": [
                    "Depreciation: During the year, the company revised and extended the useful life of office infrastructure assets from 10 years to 20 years, reducing depreciation charge.",
                    "Provisioning norms for non-performing stage-3 assets were modified from earlier 90-day recognition thresholds.",
                ],
            },
            {
                "heading": "Related Party Transactions",
                "paragraphs": [
                    "Loans and advances given to promoter group entities and associates jumped to INR 4,250.00 crore, largely unsecured and interest-free without fixed repayment terms.",
                    "Corporate guarantees issued on behalf of subsidiaries rose to INR 1,890.00 crore.",
                    "Balances outstanding receivable from related parties increased sharply with overdue amounts.",
                ],
            },
            {
                "heading": "Contingent Liabilities and Commitments",
                "paragraphs": [
                    "Total contingent liabilities rose to INR 1,920.00 crore including invocation of guarantee claims and adverse order penalties under SEBI and income tax proceedings.",
                ],
            },
        ],
    )

    healthy_prev = _build_pdf(
        base_dir / "Sample_Healthy_PeerHFC_FY2017_18.pdf",
        "DEMO: Prudent National Housing Finance Ltd. — Annual Report FY 2017-18",
        "Demonstration Healthy Peer Baseline (Clearly Labeled Sample Data)",
        [
            {
                "heading": "Independent Auditor's Report",
                "paragraphs": [
                    "Report on the Consolidated Financial Statements for the year ended March 31, 2018.",
                    "In our opinion, the financial statements give a true and fair view in conformity with Ind AS.",
                    "No material weakness was observed in internal financial controls.",
                ],
            },
            {
                "heading": "Management Discussion and Analysis",
                "paragraphs": [
                    "Prudent National Housing Finance maintained conservative underwriting, stable asset quality, and positive liquidity coverage across all maturity buckets.",
                ],
            },
            {
                "heading": "Consolidated Balance Sheet as at March 31, 2018",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2017-18", "FY 2016-17"],
                        ["Total Current Assets", "12400.00", "11100.00"],
                        ["Cash and cash equivalents", "2600.00", "2200.00"],
                        ["Trade receivables", "640.00", "590.00"],
                        ["Inventories", "40.00", "38.00"],
                        ["Total Current Liabilities", "7800.00", "7100.00"],
                        ["Total Borrowings", "42000.00", "38000.00"],
                        ["Total Equity", "11800.00", "10400.00"],
                    ]
                ],
            },
            {
                "heading": "Statement of Profit and Loss for the year ended March 31, 2018",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2017-18", "FY 2016-17"],
                        ["Revenue from operations", "7200.00", "6400.00"],
                        ["Profit before finance costs and tax", "5100.00", "4550.00"],
                        ["Finance costs", "2950.00", "2650.00"],
                        ["Profit for the year", "1580.00", "1390.00"],
                    ]
                ],
            },
            {
                "heading": "Cash Flow Statement for the year ended March 31, 2018",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2017-18", "FY 2016-17"],
                        ["Net cash generated from operating activities", "1420.00", "1280.00"],
                    ]
                ],
            },
            {
                "heading": "Significant Accounting Policies",
                "paragraphs": [
                    "Revenue recognition follows effective interest rate under Ind AS 109 consistently across periods.",
                ],
            },
            {
                "heading": "Related Party Transactions",
                "paragraphs": [
                    "Loans and advances to wholly owned subsidiary stood at INR 210.00 crore on arm's length secured terms.",
                ],
            },
            {
                "heading": "Contingent Liabilities and Commitments",
                "paragraphs": [
                    "Total contingent liabilities toward routine income tax assessments stood at INR 115.00 crore.",
                ],
            },
        ],
    )

    healthy_curr = _build_pdf(
        base_dir / "Sample_Healthy_PeerHFC_FY2018_19.pdf",
        "DEMO: Prudent National Housing Finance Ltd. — Annual Report FY 2018-19",
        "Demonstration Healthy Peer Follow-Up (Clearly Labeled Sample Data)",
        [
            {
                "heading": "Independent Auditor's Report",
                "paragraphs": [
                    "Report on the Consolidated Financial Statements for the year ended March 31, 2019.",
                    "In our opinion, the financial statements give a true and fair view in conformity with Ind AS.",
                    "No material weakness was observed in internal financial controls.",
                ],
            },
            {
                "heading": "Management Discussion and Analysis",
                "paragraphs": [
                    "The company expanded retail mortgage disbursements by 14 percent while preserving strong capital adequacy and comfortable liquidity.",
                ],
            },
            {
                "heading": "Consolidated Balance Sheet as at March 31, 2019",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2018-19", "FY 2017-18"],
                        ["Total Current Assets", "13900.00", "12400.00"],
                        ["Cash and cash equivalents", "3050.00", "2600.00"],
                        ["Trade receivables", "690.00", "640.00"],
                        ["Inventories", "42.00", "40.00"],
                        ["Total Current Liabilities", "8400.00", "7800.00"],
                        ["Total Borrowings", "45500.00", "42000.00"],
                        ["Total Equity", "13400.00", "11800.00"],
                    ]
                ],
            },
            {
                "heading": "Statement of Profit and Loss for the year ended March 31, 2019",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2018-19", "FY 2017-18"],
                        ["Revenue from operations", "8150.00", "7200.00"],
                        ["Profit before finance costs and tax", "5750.00", "5100.00"],
                        ["Finance costs", "3250.00", "2950.00"],
                        ["Profit for the year", "1810.00", "1580.00"],
                    ]
                ],
            },
            {
                "heading": "Cash Flow Statement for the year ended March 31, 2019",
                "tables": [
                    [
                        ["Particulars (INR Crore)", "FY 2018-19", "FY 2017-18"],
                        ["Net cash generated from operating activities", "1650.00", "1420.00"],
                    ]
                ],
            },
            {
                "heading": "Significant Accounting Policies",
                "paragraphs": [
                    "Ind AS 115 mandatory transition adopted on April 1, 2018 as notified by Ministry of Corporate Affairs with immaterial impact on fee revenue.",
                ],
            },
            {
                "heading": "Related Party Transactions",
                "paragraphs": [
                    "Loans and advances to wholly owned subsidiary stood at INR 225.00 crore on arm's length secured terms.",
                ],
            },
            {
                "heading": "Contingent Liabilities and Commitments",
                "paragraphs": [
                    "Total contingent liabilities toward routine income tax assessments stood at INR 122.00 crore.",
                ],
            },
        ],
    )

    return {
        "stressed_prev": stressed_prev,
        "stressed_curr": stressed_curr,
        "healthy_prev": healthy_prev,
        "healthy_curr": healthy_curr,
    }
