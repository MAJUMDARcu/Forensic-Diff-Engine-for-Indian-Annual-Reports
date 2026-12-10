"""Automatic Corporate Entity, Regulatory Standards, and Industry Classification Extractor."""

from dataclasses import dataclass, field
from pathlib import Path
import re

import pymupdf as fitz

CIN_RE = re.compile(
    r"\b([LU]\s*\d{5}\s*[A-Z]{2}\s*\d{4}\s*(?:PLC|PTC|FTC|GOI|SGC|OPC|NPL)\s*\d{6})\b",
    re.I,
)
ISIN_RE = re.compile(r"\b(INE[A-Z0-9]{9})\b")
BSE_CODE_RE = re.compile(r"\bBSE\s*(?:Scrip\s*)?(?:Code|Id|No\.?)?\s*[:\-–]?\s*(\d{5,6})\b", re.I)
NSE_SYM_RE = re.compile(r"\bNSE\s*(?:Symbol|Code|Ticker)?\s*[:\-–]?\s*([A-Z][A-Z0-9&-]{1,14})\b")

MEMBERS_OF_RE = re.compile(
    r"To\s+the\s+Members\s+of\s+([A-Z][A-Za-z0-9&.,'()\- ]{3,90}?(?:Limited|Ltd\.?|Corporation|Corp\.?))",
    re.I,
)
LEGAL_NAME_LINE_RE = re.compile(
    r"^([A-Z][A-Za-z0-9&.,'()\- ]{3,85}?(?:Limited|Ltd\.?))$",
    re.M,
)

FY_SPAN_RE = re.compile(r"\b(?:FY\s*)?(20\d{2})\s*[-–/]\s*(\d{2,4})\b", re.I)
YEAR_ENDED_RE = re.compile(
    r"(?:year\s+ended|ended\s+on|as\s+at)\s+(?:31(?:st)?\s+March|March\s+31),?\s*(20\d{2})\b",
    re.I,
)

# 12 Indian Corporate Industry Detection Keywords (ordered cleanly for scoring)
SECTOR_KEYWORD_RULES: dict[str, tuple[str, list[re.Pattern[str]]]] = {
    "banking": (
        "Banking (RBI Schedule III)",
        [
            re.compile(r"\b(?:banking\s+regulation\s+act|reserve\s+bank\s+of\s+india|scheduled\s+commercial\s+bank)\b", re.I),
            re.compile(r"\b(?:gross\s+npa|net\s+npa|capital\s+adequacy\s+ratio|crar|casa\s+ratio|deposits?\s+and\s+advances)\b", re.I),
        ],
    ),
    "insurance": (
        "Insurance (IRDAI)",
        [
            re.compile(r"\b(?:irdai|insurance\s+regulatory\s+and\s+development\s+authority|insurance\s+act,\s*1938)\b", re.I),
            re.compile(r"\b(?:solvency\s+ratio|net\s+earned\s+premium|claims?\s+incurred|policyholders['’]?\s+funds|combined\s+ratio)\b", re.I),
        ],
    ),
    "core_investment_company": (
        "Core Investment Company (CIC) / Group Holding NBFC",
        [
            re.compile(r"\b(?:core\s+investment\s+compan(?:y|ies)|cic[- ]nd[- ]si|systemically\s+important\s+non[- ]deposit)\b", re.I),
            re.compile(r"\b(?:adjusted\s+net\s+worth|anw|group\s+investments?|subsidiar(?:y|ies)\s+and\s+associates)\b", re.I),
        ],
    ),
    "housing_finance": (
        "Housing Finance Companies (HFC)",
        [
            re.compile(r"\b(?:housing\s+finance\s+compan(?:y|ies)|national\s+housing\s+bank|nhb\s+directions)\b", re.I),
            re.compile(r"\b(?:individual\s+housing\s+loans?|mortgage\s+portfolio|home\s+loans?)\b", re.I),
        ],
    ),
    "conglomerates": (
        "Diversified Conglomerate / Multi-Segment Group",
        [
            re.compile(r"\b(?:ind\s*as\s*108|segment\s+revenue|diversified\s+conglomerate)\b", re.I),
            re.compile(r"\b(?:petrochemicals|retail|telecom|digital\s+services|refining\s+and\s+marketing)\b", re.I),
        ],
    ),
    "nbfc": (
        "NBFC & Housing Finance",
        [
            re.compile(r"\b(?:non[- ]banking\s+financial\s+company|nbfc|housing\s+finance\s+company|national\s+housing\s+bank|nhb)\b", re.I),
            re.compile(r"\b(?:loan\s+book|assets?\s+under\s+management|aum|non[- ]convertible\s+debentures?|stage\s*3\s+assets)\b", re.I),
        ],
    ),
    "aviation": (
        "Commercial Aviation & Airlines",
        [
            re.compile(r"\b(?:airlines?|aviation|aircraft\s+fuel|aircraft\s+and\s+engines|passenger\s+revenue|dgca)\b", re.I),
            re.compile(r"\b(?:forward\s+sales\s+account|frequent\s+flyer|fleet\s+utilisation|operating\s+leases?\s+of\s+aircraft)\b", re.I),
        ],
    ),
    "pharmaceuticals": (
        "Pharmaceuticals & Healthcare",
        [
            re.compile(r"\b(?:pharmaceuticals?|active\s+pharmaceutical\s+ingredients?|api|formulations?|usfda|anda|abbreviated\s+new\s+drug)\b", re.I),
            re.compile(r"\b(?:clinical\s+trials?|research\s+and\s+development|therapeutic|schedule\s+m|who[- ]gmp)\b", re.I),
        ],
    ),
    "information_technology": (
        "Information Technology & Software Services",
        [
            re.compile(r"\b(?:information\s+technology|software\s+development|it\s+services|digital\s+transformation|cloud\s+services)\b", re.I),
            re.compile(r"\b(?:attrition\s+rate|utilisation\s+rate|fixed[- ]price\s+contracts?|time[- ]and[- ]material|unbilled\s+revenue)\b", re.I),
        ],
    ),
    "fmcg": (
        "Fast-Moving Consumer Goods (FMCG)",
        [
            re.compile(r"\b(?:fmcg|fast[- ]moving\s+consumer\s+goods|consumer\s+products?|personal\s+care|home\s+care|packaged\s+foods?)\b", re.I),
            re.compile(r"\b(?:distribution\s+reach|retail\s+outlets?|advertisement\s+and\s+sales\s+promotion|brand\s+equity)\b", re.I),
        ],
    ),
    "infrastructure": (
        "Infrastructure, EPC & BOT Projects",
        [
            re.compile(r"\b(?:epc\s+contracts?|build[- ]operate[- ]transfer|bot|hybrid\s+annuity|nhai|toll\s+collection|concession\s+agreement)\b", re.I),
            re.compile(r"\b(?:infrastructure\s+development|engineering\s+and\s+construction|order\s+book|unbilled\s+work[- ]in[- ]progress)\b", re.I),
        ],
    ),
    "energy_utilities": (
        "Energy, Power & Utilities",
        [
            re.compile(r"\b(?:power\s+generation|transmission\s+and\s+distribution|cerc|serc|power\s+purchase\s+agreement|ppa|renewable\s+energy)\b", re.I),
            re.compile(r"\b(?:megawatt|mw|kilowatt|plf|plant\s+load\s+factor|oil\s+and\s+gas|refining|natural\s+gas|regulatory\s+deferral)\b", re.I),
        ],
    ),
    "real_estate": (
        "Real Estate & Urban Development",
        [
            re.compile(r"\b(?:real\s+estate|rera|real\s+estate\s+\(regulation\s+and\s+development\)|residential\s+projects?|commercial\s+leasing)\b", re.I),
            re.compile(r"\b(?:land\s+bank|project\s+work[- ]in[- ]progress|unsold\s+inventory|percentage\s+of\s+completion|escrow\s+account)\b", re.I),
        ],
    ),
    "manufacturing": (
        "Manufacturing & Industrial Goods",
        [
            re.compile(r"\b(?:manufacturing|installed\s+capacity|capacity\s+utilisation|raw\s+materials?\s+consumed|factories\s+act)\b", re.I),
            re.compile(r"\b(?:plant\s+and\s+machinery|excise|automotive|steel|cement|chemicals|textiles|spares\s+and\s+components)\b", re.I),
        ],
    ),
}


@dataclass
class CompanyIdentificationResult:
    """Structured entity metadata extracted automatically from an annual report."""

    legal_name: str | None = None
    cin: str | None = None
    bse_code: str | None = None
    nse_symbol: str | None = None
    isin: str | None = None
    detected_fiscal_year: str | None = None
    detected_sector_key: str = "general"
    detected_sector_display: str = "General Corporate Entity"
    sector_confidence: float = 0.0
    requires_manual_sector_confirmation: bool = True
    sector_evidence_terms: list[str] = field(default_factory=list)
    reporting_basis: str = "unspecified"
    accounting_standard: str = "Ind AS (presumed)"
    reporting_unit: str = "INR Crores (presumed)"
    is_annual_report: bool = True
    document_type_label: str = "Corporate Annual Report"
    metadata_confidence: float = 0.0
    notes: list[str] = field(default_factory=list)


def normalize_fiscal_year_label(raw_fy: str | None) -> tuple[str | None, int | None]:
    """Normalize FY strings like '2018-19', 'FY 2018-2019' -> ('FY 2018-19', 2019)."""
    if not raw_fy:
        return None, None
    m = FY_SPAN_RE.search(raw_fy)
    if m:
        y1 = int(m.group(1))
        tail = m.group(2)
        y2 = (y1 // 100) * 100 + int(tail) if len(tail) == 2 else int(tail)
        if y2 == y1 + 1:
            return f"FY {y1}-{str(y2)[-2:]}", y2
    m2 = re.search(r"\b(20\d{2})\b", raw_fy)
    if m2:
        y2 = int(m2.group(1))
        return f"FY {y2 - 1}-{str(y2)[-2:]}", y2
    return raw_fy.strip(), None


def _clean_legal_name(name: str) -> str:
    cleaned = re.sub(r"\s+", " ", name).strip(" .,:;-")
    cleaned = re.sub(r"\blimited\b", "Limited", cleaned, flags=re.I)
    cleaned = re.sub(r"\bltd\.?$", "Limited", cleaned, flags=re.I)
    return cleaned


def _core_tokens(name: str | None) -> set[str]:
    if not name:
        return set()
    low = re.sub(r"\([^)]*\)", " ", name.lower())
    low = re.sub(r"\b(?:limited|ltd|private|pvt|india|the|and|of|co|company|corp|corporation)\b\.?", " ", low)
    return {t for t in re.findall(r"[a-z]{2,}", low)}


def identify_company_metadata(
    pdf_path: Path,
    page_texts: list[str] | None = None,
) -> CompanyIdentificationResult:
    """Automatically extract legal identity, CIN/BSE/NSE, FY, industry profile, standards, and units."""
    sample_texts: list[str] = []
    if page_texts:
        sample_texts = [t for t in page_texts if t]
    else:
        doc = fitz.open(str(pdf_path))
        try:
            # Sample opening pages (cover/governance), middle (statements/auditor), and late pages cleanly
            total = len(doc)
            indices = sorted(
                set(list(range(min(total, 15))) + list(range(max(0, total // 3), min(total, total // 3 + 12))))
            )
            for idx in indices:
                sample_texts.append(doc[idx].get_text("text", sort=True) or "")
        finally:
            doc.close()

    front_blob = "\n".join(sample_texts[:20])
    full_blob = "\n".join(sample_texts[:55])
    res = CompanyIdentificationResult()

    # 0. Annual Report vs Unrelated Document verification
    ar_cues = sum(
        1
        for pat in (
            r"\bannual\s+report\b",
            r"\bindependent\s+auditor",
            r"\bbalance\s+sheet\b",
            r"\bprofit\s+and\s+loss\b",
            r"\bcash\s+flow\b",
            r"\bboard['’]?s\s+report\b|\bdirectors['’]?\s+report\b",
            r"\bcorporate\s+governance\b",
        )
        if re.search(pat, full_blob, re.I)
    )
    res.is_annual_report = ar_cues >= 2
    res.document_type_label = "Indian Corporate Annual Report" if res.is_annual_report else "Non-Standard / Partial Financial Document"
    if not res.is_annual_report:
        res.notes.append("Uploaded document lacks multiple core Indian Annual Report markers (Auditor Report, Balance Sheet, P&L, Directors' Report); verify document type.")

    # 1. CIN (very reliable Indian statutory identifier)
    cin_m = CIN_RE.search(front_blob) or CIN_RE.search(full_blob)
    if cin_m:
        res.cin = re.sub(r"\s+", "", cin_m.group(1).upper())

    isin_m = ISIN_RE.search(front_blob)
    if isin_m:
        res.isin = isin_m.group(1).upper()

    bse_m = BSE_CODE_RE.search(front_blob) or BSE_CODE_RE.search(full_blob)
    if bse_m:
        res.bse_code = bse_m.group(1)

    nse_m = NSE_SYM_RE.search(front_blob) or NSE_SYM_RE.search(full_blob)
    if nse_m:
        cand_sym = nse_m.group(1).upper()
        if cand_sym not in {"INDIA", "LTD", "LIMITED", "CODE", "SYMBOL", "BSE"}:
            res.nse_symbol = cand_sym

    # 2. Legal Company Name ("To the Members of ..." or repeated top page header + Limited line)
    mem_m = MEMBERS_OF_RE.search(full_blob)
    if mem_m:
        res.legal_name = _clean_legal_name(mem_m.group(1))
    else:
        candidates = LEGAL_NAME_LINE_RE.findall(front_blob)
        filtered = [
            _clean_legal_name(c)
            for c in candidates
            if 8 <= len(c) <= 85
            and not any(bad in c.lower() for bad in ("subsidiary", "associate", "annual report", "auditors", "chartered accountants"))
        ]
        if filtered:
            # Prefer most frequent header line
            freq: dict[str, int] = {}
            for item in filtered:
                freq[item] = freq.get(item, 0) + 1
            res.legal_name = max(freq.items(), key=lambda kv: kv[1])[0]

    # 3. Detected Fiscal Year (prefer FY 20XX-YY or "ended March 31, 20XX" on opening/statement headings)
    fy_counts: dict[str, int] = {}
    for m in YEAR_ENDED_RE.finditer(full_blob):
        yr = int(m.group(1))
        lbl = f"FY {yr - 1}-{str(yr)[-2:]}"
        fy_counts[lbl] = fy_counts.get(lbl, 0) + 3
    for m in FY_SPAN_RE.finditer(front_blob):
        lbl, _ = normalize_fiscal_year_label(m.group(0))
        if lbl:
            fy_counts[lbl] = fy_counts.get(lbl, 0) + 1
    if fy_counts:
        # Pick highest-weighted recent year when unambiguous
        best_fy = max(fy_counts.items(), key=lambda kv: (kv[1], kv[0]))[0]
        res.detected_fiscal_year = best_fy

    # 4. Reporting Basis & Accounting Standards & Units
    low_full = full_blob.lower()
    has_cons = "consolidated balance sheet" in low_full or "consolidated financial statements" in low_full
    has_stand = "standalone balance sheet" in low_full or "standalone financial statements" in low_full
    if has_cons and has_stand:
        res.reporting_basis = "mixed_consolidated_and_standalone"
    elif has_cons:
        res.reporting_basis = "consolidated"
    elif has_stand:
        res.reporting_basis = "standalone"

    if "irdai" in low_full and "insurance act" in low_full:
        res.accounting_standard = "IRDAI Regulations & Accounting Standards (AS)"
    elif "banking regulation act" in low_full or ("third schedule" in low_full and "rbi" in low_full):
        res.accounting_standard = "Banking Regulation Act 1949 (RBI Form A/B & AS)"
    elif re.search(r"\bind\s*as\b|indian\s+accounting\s+standards", low_full):
        res.accounting_standard = "Ind AS (Companies Indian Accounting Standards Rules, 2015)"
    elif "accounting standards" in low_full or "schedule iii" in low_full:
        res.accounting_standard = "IGAAP (Companies Accounting Standards / Schedule III)"

    for unit_pat, unit_lbl in (
        (r"amounts?\s+in\s*(?:₹|rs\.?|inr)?\s*crores?\b", "INR Crores"),
        (r"amounts?\s+in\s*(?:₹|rs\.?|inr)?\s*lakhs?\b", "INR Lakhs"),
        (r"amounts?\s+in\s*(?:₹|rs\.?|inr)?\s*millions?\b", "INR Millions"),
        (r"amounts?\s+in\s*(?:₹|rs\.?|inr)?\s*thousands?\b", "INR Thousands"),
        (r"amounts?\s+in\s*(?:₹|rs\.?|inr)?\s*billions?\b", "INR Billions"),
        (r"amounts?\s+in\s*(?:₹|rupees|inr)\b", "INR Rupees"),
    ):
        if re.search(unit_pat, full_blob, re.I):
            res.reporting_unit = unit_lbl
            break

    # 5. Industry Classification Scoring across 12 profiles
    best_key = "general"
    best_disp = "General Corporate Entity"
    best_hits = 0
    best_terms: list[str] = []
    for sec_key, (disp, pats) in SECTOR_KEYWORD_RULES.items():
        terms: list[str] = []
        hit_count = 0
        for p in pats:
            matches = p.findall(full_blob)
            if matches:
                hit_count += len(matches)
                terms.extend(str(x).strip() for x in matches[:3])
        if hit_count > best_hits:
            best_hits = hit_count
            best_key = sec_key
            best_disp = disp
            best_terms = list(dict.fromkeys(terms))[:5]

    if best_hits >= 3:
        res.detected_sector_key = best_key
        res.detected_sector_display = best_disp
        res.sector_confidence = round(min(0.95, 0.55 + best_hits * 0.04), 3)
        res.requires_manual_sector_confirmation = res.sector_confidence < 0.72
    else:
        res.detected_sector_key = "general"
        res.detected_sector_display = "General Corporate Entity"
        res.sector_confidence = round(best_hits * 0.15, 3)
        res.requires_manual_sector_confirmation = True
        res.notes.append(
            "Industry could not be determined with high confidence from extracted text; using General Corporate profile pending analyst confirmation."
        )

    res.sector_evidence_terms = best_terms
    conf_parts = [
        1.0 if res.legal_name else 0.0,
        1.0 if res.cin else 0.3,
        1.0 if res.detected_fiscal_year else 0.0,
        res.sector_confidence,
    ]
    res.metadata_confidence = round(sum(conf_parts) / len(conf_parts), 3)
    return res


def validate_comparison_compatibility(
    company_name: str,
    prev_meta: dict,
    curr_meta: dict,
    prev_fy: str,
    curr_fy: str,
    prev_scope: str,
    curr_scope: str,
) -> list[str]:
    """Validate that two reports represent the same legal entity and compatible chronological periods/scopes.

    Returns a list of fatal incompatibility reasons (empty list = valid pair).
    """
    errors: list[str] = []

    p_cin = (prev_meta or {}).get("cin")
    c_cin = (curr_meta or {}).get("cin")
    if p_cin and c_cin and p_cin != c_cin:
        errors.append(
            f"Corporate Identity Number (CIN) mismatch: Prior report carries CIN '{p_cin}' while current report carries CIN '{c_cin}'. Different legal entities cannot be compared."
        )

    p_name = (prev_meta or {}).get("legal_name")
    c_name = (curr_meta or {}).get("legal_name")
    if p_name and c_name:
        pt, ct = _core_tokens(p_name), _core_tokens(c_name)
        if pt and ct:
            overlap = len(pt & ct) / max(len(pt | ct), 1)
            if overlap < 0.40:
                errors.append(
                    f"Extracted legal entity mismatch: '{p_name}' vs '{c_name}'."
                )

    # Check report belongs to selected company if extracted legal name strongly contradicts company_name
    sel_tokens = _core_tokens(company_name)
    for label, ext_name in (("Prior", p_name), ("Current", c_name)):
        if sel_tokens and ext_name:
            et = _core_tokens(ext_name)
            if et and len(sel_tokens & et) == 0 and len(et) >= 2 and len(sel_tokens) >= 2:
                errors.append(
                    f"{label} report legal entity ('{ext_name}') does not match selected company ('{company_name}')."
                )

    _, p_yr = normalize_fiscal_year_label(prev_fy)
    _, c_yr = normalize_fiscal_year_label(curr_fy)
    if p_yr is not None and c_yr is not None:
        if c_yr < p_yr:
            errors.append(
                f"Chronological period error: current fiscal year ({curr_fy}) precedes previous fiscal year ({prev_fy})."
            )
        elif c_yr == p_yr:
            errors.append(
                f"Incompatible reporting periods: both selected reports are labeled for the same fiscal year ({prev_fy})."
            )

    if {prev_scope, curr_scope} == {"consolidated", "standalone"}:
        errors.append(
            f"Incompatible financial reporting scopes: one report is '{prev_scope}' only while the other is '{curr_scope}' only."
        )

    return errors
