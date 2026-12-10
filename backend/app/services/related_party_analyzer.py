"""Module B: Structured Related Party Transaction (Ind AS 24 / AS 18) forensic analyzer."""

from dataclasses import dataclass, field
import re

from app.services.financial_extractor import detect_unit, parse_indian_amount
from app.services.section_classifier import IdentifiedSection
from app.services.text_comparator import extract_sentences_with_pages


@dataclass
class StructuredRPTEntry:
    """Structured Ind AS 24 related-party record with entity, relationship, category, normalized amount, and page provenance."""

    related_party_name: str
    relationship_type: str
    transaction_type: str
    amount_raw: float
    original_unit: str
    amount_crores: float
    outstanding_balance_crores: float | None
    fiscal_year: str
    page_number: int
    has_risk_modifier: bool
    raw_text: str


@dataclass
class RPTSignal:
    """Structured warning signal from Related Party disclosure comparison."""

    title: str
    severity: str
    previous_observation: str
    current_observation: str
    evidence_snippet: str
    page_number: int | None
    previous_page_number: int | None
    change_explanation: str
    score_contribution: float
    score_reason: str
    confidence_level: str
    alternative_explanations: list[str] = field(default_factory=list)
    structured_entries: list[StructuredRPTEntry] = field(default_factory=list)


AMOUNT_WITH_UNIT_RE = re.compile(
    r"(?:₹|rs\.?|inr)?\s*\(?([0-9][0-9,]*(?:\.[0-9]+)?)\)?\s*(crores?|cr\b|lakhs?|millions?|billions?|thousands?)?",
    re.I,
)

RPT_CATEGORIES: list[tuple[str, str, re.Pattern[str], float]] = [
    (
        "loans_advances",
        "Loans & Advances to Related Parties / Subsidiaries",
        re.compile(r"\b(?:loans?\s+(?:and\s+)?advances?\s+(?:given|granted|to)|inter[- ]corporate\s+deposits?|icd\b)\b", re.I),
        28.0,
    ),
    (
        "guarantees",
        "Corporate Guarantees / Collateral on Behalf of Related Parties",
        re.compile(r"\b(?:corporate\s+guarantees?|guarantees?\s+(?:given|issued|outstanding)|letter\s+of\s+comfort)\b", re.I),
        24.0,
    ),
    (
        "promoter_director",
        "Transactions with Promoters, Directors, or Group Entities",
        re.compile(r"\b(?:promoter|key\s+management\s+personnel|kmp|entities\s+controlled\s+by\s+directors|associate\s+companies)\b", re.I),
        20.0,
    ),
    (
        "outstanding_balances",
        "Year-End Outstanding Receivables / Balances Due from Related Parties",
        re.compile(r"\b(?:balances?\s+outstanding|amount\s+receivable\s+from|dues\s+from\s+related\s+parties|closing\s+balance)\b", re.I),
        22.0,
    ),
    (
        "total_rpt",
        "Total Related-Party Transaction Volume",
        re.compile(r"\btotal\s+related\s+party\s+transactions\b", re.I),
        25.0,
    ),
]

RISK_MODIFIERS_RE = re.compile(
    r"\b(?:unsecured|interest[- ]free|written\s+off|doubtful|impairment|overdue|default|without\s+repayment\s+terms)\b",
    re.I,
)

RELATIONSHIP_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("Holding / Parent Company", re.compile(r"\b(?:holding\s+company|parent\s+company|ultimate\s+holding)\b", re.I)),
    ("Subsidiary", re.compile(r"\b(?:wholly[- ]owned\s+)?subsidiar(?:y|ies)\b", re.I)),
    ("Associate / Joint Venture", re.compile(r"\b(?:associate|joint\s+venture|jv)\b", re.I)),
    ("Promoter / Director / KMP", re.compile(r"\b(?:promoter|key\s+management\s+personnel|kmp|managing\s+director|relative\s+of)\b", re.I)),
    ("Enterprise Over Which KMP Exercises Influence", re.compile(r"\b(?:enterprises?\s+(?:owned|controlled|influenced)|group\s+(?:entity|entities|company))\b", re.I)),
]


def _classify_relationship(text: str, current_heading_rel: str = "Related Party") -> str:
    for rel_name, pat in RELATIONSHIP_PATTERNS:
        if pat.search(text):
            return rel_name
    return current_heading_rel


def _classify_transaction_type(text: str) -> str:
    for key, _lbl, pat, _w in RPT_CATEGORIES:
        if pat.search(text):
            return key
    if re.search(r"\b(?:sale|revenue|services?\s+rendered|royalty\s+income)\b", text, re.I):
        return "sales_services"
    if re.search(r"\b(?:purchase|procure|remuneration|sitting\s+fees|rent\s+paid)\b", text, re.I):
        return "purchases_expenses"
    return "other_rpt"


def _unit_multiplier(unit_label: str) -> float:
    low = unit_label.lower()
    if "lakh" in low:
        return 0.01
    if "million" in low:
        return 0.1
    if "billion" in low:
        return 100.0
    if "thousand" in low:
        return 0.0001
    if "rupee" in low:
        return 1e-7
    return 1.0


def extract_structured_rpt_entries(
    section: IdentifiedSection | None,
    fiscal_year: str = "Current FY",
    fallback_unit: str = "INR Crores",
) -> list[StructuredRPTEntry]:
    """Extract structured Ind AS 24 related-party transactions, balances, units, entities, and page references."""
    if not section:
        return []

    default_unit, default_mult = detect_unit(section.text_content[:1200])
    if default_unit == "INR Crores" and fallback_unit != "INR Crores" and "crore" not in section.text_content[:1200].lower():
        default_unit = fallback_unit
        default_mult = _unit_multiplier(fallback_unit)

    entries: list[StructuredRPTEntry] = []
    seen_keys: set[tuple[str, str, float, int]] = set()
    active_rel = "Related Party"

    # 1. Structured tables first (higher column alignment precision)
    for table in section.tables_json:
        if not table or len(table) < 2:
            continue
        header_row = " ".join(c or "" for c in table[0]).lower()
        t_unit, t_mult = detect_unit("\n".join(" ".join(c or "" for c in r) for r in table[:2]))
        if t_unit == "INR Crores" and "crore" not in header_row:
            t_unit, t_mult = default_unit, default_mult

        # Locate optional entity column, transaction amount column, and outstanding balance column
        cols = [c.lower().strip() for c in table[0]]
        bal_col_idx: int | None = None
        amt_col_idx: int | None = None
        for idx, col in enumerate(cols):
            if any(k in col for k in ("outstanding", "balance", "closing")):
                bal_col_idx = idx
            elif amt_col_idx is None and any(k in col for k in ("amount", "value", "transaction", "202", "201", "fy")):
                amt_col_idx = idx

        for row in table[1:]:
            cells = [(c or "").strip() for c in row]
            row_str = " ".join(cells)
            if not row_str.strip():
                continue
            row_rel = _classify_relationship(row_str, active_rel)
            if len([c for c in cells if c]) == 1 and row_rel != active_rel:
                active_rel = row_rel
                continue

            party_name = cells[0] if cells[0] and not re.fullmatch(r"[\d,.\-()]+", cells[0]) else row_rel
            tx_type = _classify_transaction_type(row_str)
            has_mod = bool(RISK_MODIFIERS_RE.search(row_str))

            raw_amt: float | None = None
            out_bal_cr: float | None = None
            if amt_col_idx is not None and amt_col_idx < len(cells):
                raw_amt, _ = parse_indian_amount(cells[amt_col_idx])
            if bal_col_idx is not None and bal_col_idx < len(cells):
                b_raw, _ = parse_indian_amount(cells[bal_col_idx])
                if b_raw is not None:
                    out_bal_cr = round(b_raw * t_mult, 4)

            if raw_amt is None:
                # Scan non-header numeric cells carefully (ignoring standalone year tokens 1990-2035)
                for c in cells[1:]:
                    v, conf = parse_indian_amount(c)
                    if v is not None and conf >= 0.75 and not (1990 <= v <= 2035 and "." not in c):
                        raw_amt = v
                        break

            if raw_amt is not None and raw_amt > 0:
                amt_cr = round(raw_amt * t_mult, 4)
                dedup_k = (party_name[:40].lower(), tx_type, amt_cr, section.start_page)
                if dedup_k not in seen_keys:
                    seen_keys.add(dedup_k)
                    entries.append(
                        StructuredRPTEntry(
                            related_party_name=party_name[:120],
                            relationship_type=row_rel,
                            transaction_type=tx_type,
                            amount_raw=raw_amt,
                            original_unit=t_unit,
                            amount_crores=amt_cr,
                            outstanding_balance_crores=out_bal_cr,
                            fiscal_year=fiscal_year,
                            page_number=section.start_page,
                            has_risk_modifier=has_mod,
                            raw_text=row_str[:300],
                        )
                    )

    # 2. Narrative / positional lines from extracted section text
    for item in extract_sentences_with_pages(section.text_content, section.start_page):
        txt = item.text
        rel = _classify_relationship(txt, active_rel)
        tx_type = _classify_transaction_type(txt)
        if tx_type == "other_rpt" and not RISK_MODIFIERS_RE.search(txt):
            continue

        # Check local sentence unit override
        s_unit, s_mult = detect_unit(txt)
        if s_unit == "INR Crores" and "crore" not in txt.lower() and "cr" not in txt.lower():
            s_unit, s_mult = default_unit, default_mult

        sanitized = re.sub(
            r"\b(?:note\s+(?:no\.?\s*)?\d+|ind\s+as\s+\d+|section\s+\d+|\d{1,2}\s+(?:jan|feb|mar|march|apr|april|may|jun|june|jul|july|aug|sep|oct|nov|dec)\w*\s*\d{2,4})\b",
            " ",
            txt,
            flags=re.I,
        )
        # Extract monetary figures cleanly, preferring figures with explicit currency/unit anchors
        best_val: float | None = None
        for m in AMOUNT_WITH_UNIT_RE.finditer(sanitized):
            raw_str = m.group(1).replace(",", "")
            try:
                val = float(raw_str)
            except ValueError:
                continue
            if 1990 <= val <= 2035 and "." not in raw_str:
                continue
            if val <= 0:
                continue
            if m.group(2):
                u_tok = m.group(2).lower()
                if "lakh" in u_tok:
                    s_unit, s_mult = "INR Lakhs", 0.01
                elif "million" in u_tok:
                    s_unit, s_mult = "INR Millions", 0.1
                elif "billion" in u_tok:
                    s_unit, s_mult = "INR Billions", 100.0
                elif "thousand" in u_tok:
                    s_unit, s_mult = "INR Thousands", 0.0001
                elif "cr" in u_tok:
                    s_unit, s_mult = "INR Crores", 1.0
                best_val = val
                break
            if best_val is None:
                best_val = val

        if best_val is not None:
            party_m = re.search(
                r"\b(?:to|from|with|by)\s+([A-Z][A-Za-z0-9&.,'()\- ]{2,60}?(?:Limited|Ltd\.?|Pvt\.?\s*Ltd\.?|LLP|Holdings|Enterprise|Corp\.?|Bank|Services))",
                txt,
            )
            party_name = party_m.group(1).strip() if party_m else rel
            amt_cr = round(best_val * s_mult, 4)
            dedup_k = (party_name[:40].lower(), tx_type, amt_cr, item.page_number)
            if dedup_k not in seen_keys:
                seen_keys.add(dedup_k)
                entries.append(
                    StructuredRPTEntry(
                        related_party_name=party_name[:120],
                        relationship_type=rel,
                        transaction_type=tx_type,
                        amount_raw=best_val,
                        original_unit=s_unit,
                        amount_crores=amt_cr,
                        outstanding_balance_crores=amt_cr if tx_type == "outstanding_balances" else None,
                        fiscal_year=fiscal_year,
                        page_number=item.page_number,
                        has_risk_modifier=bool(RISK_MODIFIERS_RE.search(txt)),
                        raw_text=txt[:300],
                    )
                )

    return entries


def _extract_category_amounts(section: IdentifiedSection | None, key: str, pattern: re.Pattern[str]) -> tuple[float | None, int | None, str | None, bool, list[StructuredRPTEntry]]:
    """Aggregate normalized INR Crore totals cleanly per distinct RPT category without cross-category mixing."""
    if not section:
        return None, None, None, False, []
    entries = [e for e in extract_structured_rpt_entries(section) if e.transaction_type == key]
    if entries:
        total_cr = round(sum(e.amount_crores for e in entries), 2)
        top = max(entries, key=lambda e: e.amount_crores)
        return total_cr, top.page_number, top.raw_text, any(e.has_risk_modifier for e in entries), entries

    # Fallback sentence match for qualitative-only modifiers without figures
    for item in extract_sentences_with_pages(section.text_content, section.start_page):
        if pattern.search(item.text):
            return None, item.page_number, item.text, bool(RISK_MODIFIERS_RE.search(item.text)), []
    return None, None, None, False, []


def analyze_related_party_transactions(
    prev_sections: dict[str, IdentifiedSection],
    curr_sections: dict[str, IdentifiedSection],
) -> tuple[float, list[RPTSignal]]:
    """Analyze Ind AS 24 / AS 18 related-party disclosures across consecutive years without mixing categories or units."""
    prev_rpt = prev_sections.get("related_party_transactions") or prev_sections.get("notes_to_accounts")
    curr_rpt = curr_sections.get("related_party_transactions") or curr_sections.get("notes_to_accounts")

    if not curr_rpt:
        return 0.0, []

    signals: list[RPTSignal] = []
    raw_score = 0.0

    for key, label, pat, weight in RPT_CATEGORIES:
        prev_amt, prev_page, prev_sent, prev_mod, _ = _extract_category_amounts(prev_rpt, key, pat)
        curr_amt, curr_page, curr_sent, curr_mod, curr_entries = _extract_category_amounts(curr_rpt, key, pat)

        if curr_sent is None:
            continue

        # Quantitative jump check strictly using unit-normalized INR Crores within the same RPT category
        if prev_amt and curr_amt and prev_amt > 0:
            pct_increase = ((curr_amt - prev_amt) / prev_amt) * 100.0
            if pct_increase >= 50.0 or (pct_increase >= 25.0 and curr_mod):
                severity = "high" if (pct_increase >= 100.0 or curr_mod) else "moderate"
                contrib = weight if severity == "high" else round(weight * 0.65, 2)
                raw_score += contrib
                signals.append(
                    RPTSignal(
                        title=f"Significant Increase in {label}",
                        severity=severity,
                        previous_observation=f"Prior normalized total INR {prev_amt:,.2f} Cr ({prev_sent[:160] if prev_sent else 'recorded'})",
                        current_observation=f"Current normalized total INR {curr_amt:,.2f} Cr (+{pct_increase:.1f}%): {curr_sent[:160]}",
                        evidence_snippet=curr_sent[:380],
                        page_number=curr_page,
                        previous_page_number=prev_page,
                        change_explanation=(
                            f"Reported {key.replace('_', ' ')} exposure rose by {pct_increase:.1f}% YoY (unit-normalized to INR Crores)"
                            + (" with risk-qualifying terms (e.g., unsecured/interest-free/overdue)." if curr_mod else ".")
                        ),
                        score_contribution=contrib,
                        score_reason=f"Normalized related-party exposure grew +{pct_increase:.1f}% (threshold >=25-50%).",
                        confidence_level="high" if curr_mod else "medium",
                        alternative_explanations=[
                            "Centralized group treasury / cash-pooling arrangement with wholly owned operating subsidiaries.",
                            "Planned capex, project SPV funding, or acquisition bridge financing approved by the Audit Committee.",
                        ],
                        structured_entries=curr_entries,
                    )
                )
        elif curr_mod and not prev_mod:
            contrib = round(weight * 0.85, 2)
            raw_score += contrib
            signals.append(
                RPTSignal(
                    title=f"Newly Disclosed Risk Terms in {label}",
                    severity="high",
                    previous_observation=prev_sent[:220] if prev_sent else "No unsecured/overdue/impairment modifiers noted.",
                    current_observation=curr_sent[:240],
                    evidence_snippet=curr_sent[:380],
                    page_number=curr_page,
                    previous_page_number=prev_page,
                    change_explanation="Related-party note newly introduces risk qualifiers such as unsecured, interest-free, overdue, or doubtful.",
                    score_contribution=contrib,
                    score_reason="Qualitative deterioration in related-party terms without prior-year precedent.",
                    confidence_level="medium",
                    alternative_explanations=[
                        "Enhanced Ind AS 24 disclosure granularity requested by statutory auditors.",
                        "Temporary working-capital support to a subsidiary undergoing project commissioning.",
                    ],
                    structured_entries=curr_entries,
                )
            )
        elif prev_amt is None and curr_amt is not None and curr_amt >= 100.0:
            contrib = round(weight * 0.55, 2)
            raw_score += contrib
            signals.append(
                RPTSignal(
                    title=f"Newly Reported Exposure in {label}",
                    severity="moderate",
                    previous_observation="No comparable figure detected in prior-year RPT note.",
                    current_observation=f"Disclosed figure INR {curr_amt:,.2f} Cr: {curr_sent[:200]}",
                    evidence_snippet=curr_sent[:380],
                    page_number=curr_page,
                    previous_page_number=prev_page,
                    change_explanation="Material related-party exposure appears without a clear prior-year baseline.",
                    score_contribution=contrib,
                    score_reason="Newly appearing RPT exposure exceeding INR 100 Crores (requires analyst verification).",
                    confidence_level="low",
                    alternative_explanations=[
                        "New subsidiary incorporation or business reorganization bringing inter-company balances into scope.",
                        "Disaggregation of previously pooled line items.",
                    ],
                    structured_entries=curr_entries,
                )
            )

    return round(min(100.0, raw_score), 2), signals
