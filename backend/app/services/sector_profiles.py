"""Configuration-driven Sector Intelligence framework loading profiles from versioned JSON."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path


CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "sector_profiles.json"


@dataclass(frozen=True)
class SectorProfile:
    """Industry-specific thresholds, regulatory regime, key warning indicators, and caveats."""

    sector_key: str
    display_name: str
    current_ratio_healthy_min: float | None
    current_ratio_distress_max: float | None
    debt_to_equity_elevated_min: float | None
    interest_coverage_distress_max: float
    inventory_turnover_applicable: bool
    current_ratios_applicable: bool
    regulatory_framework: str
    notes: str
    caveats: list[str] = field(default_factory=list)
    key_warning_indicators: list[str] = field(default_factory=list)
    requires_manual_confirmation: bool = False
    historical_applicability_dates: dict[str, str] = field(default_factory=dict)


def _load_profiles_from_config() -> dict[str, SectorProfile]:
    raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    profiles: dict[str, SectorProfile] = {}
    for key, cfg in raw.get("profiles", {}).items():
        profiles[key] = SectorProfile(
            sector_key=key,
            display_name=str(cfg["display_name"]),
            current_ratio_healthy_min=cfg.get("current_ratio_healthy_min"),
            current_ratio_distress_max=cfg.get("current_ratio_distress_max"),
            debt_to_equity_elevated_min=cfg.get("debt_to_equity_elevated_min"),
            interest_coverage_distress_max=float(cfg.get("interest_coverage_distress_max", 1.5)),
            inventory_turnover_applicable=bool(cfg.get("inventory_turnover_applicable", True)),
            current_ratios_applicable=bool(cfg.get("current_ratios_applicable", True)),
            regulatory_framework=str(cfg.get("regulatory_framework", "")),
            notes=str(cfg.get("notes", "")),
            caveats=list(cfg.get("caveats", [])),
            key_warning_indicators=list(cfg.get("key_warning_indicators", [])),
            requires_manual_confirmation=bool(cfg.get("requires_manual_confirmation", False)),
            historical_applicability_dates=dict(cfg.get("historical_applicability_dates", {})),
        )
    return profiles


SECTOR_PROFILES: dict[str, SectorProfile] = _load_profiles_from_config()


def reload_sector_profiles() -> dict[str, SectorProfile]:
    """Hot-reload sector configuration without restarting Python or modifying code."""
    global SECTOR_PROFILES
    SECTOR_PROFILES = _load_profiles_from_config()
    return SECTOR_PROFILES


def resolve_sector_profile(sector_name: str | None) -> SectorProfile:
    """Map free-text sector labels or industry identifiers to config-driven SectorProfiles."""
    s = (sector_name or "").lower()
    if s in SECTOR_PROFILES:
        return SECTOR_PROFILES[s]
    if any(k in s for k in ("airline", "aviation", "airways", "air transport")):
        return SECTOR_PROFILES["airline"]
    if any(k in s for k in ("insurance", "irdai", "life assurance", "general insurance")):
        return SECTOR_PROFILES["insurance"]
    if any(k in s for k in ("core investment", "cic", "group holding nbfc")):
        return SECTOR_PROFILES["core_investment_company"]
    if any(k in s for k in ("housing finance", "hfc")) and "nbfc" not in s:
        return SECTOR_PROFILES["housing_finance"]
    if "bank" in s and "nbfc" not in s and "non-bank" not in s:
        return SECTOR_PROFILES["bank"]
    if any(k in s for k in ("nbfc", "financial service", "lending", "finserv", "finance")):
        return SECTOR_PROFILES["nbfc"]
    if any(k in s for k in ("pharma", "biotech", "healthcare", "drug", "clinical")):
        return SECTOR_PROFILES["pharmaceuticals"]
    if any(k in s for k in ("fmcg", "consumer goods", "packaged food", "personal care", "beverages")):
        return SECTOR_PROFILES["fmcg"]
    if any(k in s for k in ("power generation", "utility", "utilities", "grid", "discom")) and "oil" not in s:
        return SECTOR_PROFILES["utilities"] if any(k in s for k in ("utilities", "utility", "grid", "discom")) and "energy" not in s else SECTOR_PROFILES["energy_utilities"]
    if any(k in s for k in ("oil", "refining", "petroleum")) and "power" not in s and "utilities" not in s:
        return SECTOR_PROFILES["energy"]
    if any(k in s for k in ("energy", "power", "renewable", "solar")):
        return SECTOR_PROFILES["energy_utilities"]
    if any(k in s for k in ("real estate", "realty", "property", "rera", "housing dev", "township")):
        return SECTOR_PROFILES["real_estate"]
    if any(k in s for k in ("conglomerate", "diversified group", "multi-segment")) and "miscellaneous" not in s:
        return SECTOR_PROFILES["conglomerates"]
    if any(k in s for k in ("infra", "construction", "epc", "road", "bot", "port", "transport")):
        return SECTOR_PROFILES["infrastructure"]
    if any(k in s for k in ("tech", "software", "it service", "information_technology", "digital", "saas")):
        return SECTOR_PROFILES["technology"]
    if any(k in s for k in ("manufactur", "auto", "steel", "cement", "chemical", "textile", "alloy", "industrial")):
        return SECTOR_PROFILES["manufacturing"]
    return SECTOR_PROFILES["general"]
