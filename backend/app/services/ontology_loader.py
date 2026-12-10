"""Versioned Financial Terminology Ontology loader + semantic fallback preventing hardcoded label rules."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.core.logging_config import logger


CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"
DEFAULT_ONTOLOGY_PATH = CONFIG_DIR / "financial_ontology.json"


@dataclass(frozen=True)
class OntologyConcept:
    canonical_field: str
    statement_types: tuple[str, ...]
    hierarchy_role: str  # grand_total | total | subtotal | component
    valid_contexts: tuple[str, ...]
    include_patterns: tuple[re.Pattern[str], ...]
    exclude_patterns: tuple[re.Pattern[str], ...]
    semantic_exemplars: tuple[str, ...] = ()


_ONTOLOGY_CACHE: dict[str, object] = {"version": "0", "concepts": [], "vectorizer": None, "matrix": None, "corpus_idx": []}


def load_financial_ontology(force_reload: bool = False) -> tuple[str, list[OntologyConcept]]:
    """Load versioned canonical financial concepts and build char/word TF-IDF semantic index."""
    if _ONTOLOGY_CACHE["concepts"] and not force_reload:
        return str(_ONTOLOGY_CACHE["version"]), list(_ONTOLOGY_CACHE["concepts"])  # type: ignore[arg-type]

    raw = json.loads(DEFAULT_ONTOLOGY_PATH.read_text(encoding="utf-8"))
    concepts: list[OntologyConcept] = []
    corpus_texts: list[str] = []
    corpus_idx: list[int] = []

    for entry in raw.get("concepts", []):
        exemplars = tuple(str(x).lower() for x in entry.get("semantic_exemplars", []) if str(x).strip())
        c = OntologyConcept(
            canonical_field=str(entry["canonical_field"]),
            statement_types=tuple(entry.get("statement_types", [])),
            hierarchy_role=str(entry.get("hierarchy_role", "component")),
            valid_contexts=tuple(entry.get("valid_contexts", ["*"])),
            include_patterns=tuple(re.compile(p, re.I) for p in entry.get("include_patterns", [])),
            exclude_patterns=tuple(re.compile(p, re.I) for p in entry.get("exclude_patterns", [])),
            semantic_exemplars=exemplars,
        )
        c_idx = len(concepts)
        concepts.append(c)
        for ex in exemplars:
            corpus_texts.append(ex)
            corpus_idx.append(c_idx)

    vec = None
    mat = None
    if corpus_texts:
        try:
            vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), lowercase=True)
            mat = vec.fit_transform(corpus_texts)
        except Exception as exc:  # pragma: no cover
            logger.debug("Semantic ontology TF-IDF index skipped: %s", exc)

    _ONTOLOGY_CACHE["version"] = str(raw.get("version", "1.0.0"))
    _ONTOLOGY_CACHE["concepts"] = concepts
    _ONTOLOGY_CACHE["vectorizer"] = vec
    _ONTOLOGY_CACHE["matrix"] = mat
    _ONTOLOGY_CACHE["corpus_idx"] = corpus_idx
    logger.debug("Loaded financial ontology v%s (%d concepts).", _ONTOLOGY_CACHE["version"], len(concepts))
    return str(_ONTOLOGY_CACHE["version"]), concepts


def match_concept_from_ontology(
    clean_label_low: str,
    statement_type: str,
    bs_context: str,
    extra_mappings: dict[str, str] | None = None,
    allow_semantic_fallback: bool = True,
) -> tuple[str | None, str]:
    """Resolve an Ind AS label: Knowledge Registry -> Regex Ontology -> Semantic Exemplar Similarity."""
    if extra_mappings:
        if clean_label_low in extra_mappings:
            return extra_mappings[clean_label_low], "learned"

    _, concepts = load_financial_ontology()
    eligible: list[OntologyConcept] = []
    for concept in concepts:
        if statement_type not in concept.statement_types:
            continue
        if "*" not in concept.valid_contexts and bs_context not in concept.valid_contexts:
            continue
        if any(ep.search(clean_label_low) for ep in concept.exclude_patterns):
            continue
        eligible.append(concept)
        if any(ip.search(clean_label_low) for ip in concept.include_patterns):
            if concept.canonical_field == "borrowings_unsplit":
                if bs_context == "non_current_liabilities":
                    return "non_current_borrowings", "component"
                if bs_context == "current_liabilities":
                    return "current_borrowings", "component"
                continue
            return concept.canonical_field, concept.hierarchy_role

    # Conservative semantic fallback (char n-gram cosine similarity) ONLY on non-total components when regex misses
    vec = _ONTOLOGY_CACHE.get("vectorizer")
    mat = _ONTOLOGY_CACHE.get("matrix")
    c_map: list[int] = _ONTOLOGY_CACHE.get("corpus_idx") or []  # type: ignore[assignment]
    if (
        allow_semantic_fallback
        and vec is not None
        and mat is not None
        and len(clean_label_low) >= 8
        and eligible
        and not clean_label_low.startswith("other ")
        and "other financial" not in clean_label_low
        and "share capital" not in clean_label_low
        and "investment property" not in clean_label_low
    ):
        eligible_fields = {
            c.canonical_field
            for c in eligible
            if c.canonical_field != "borrowings_unsplit" and c.hierarchy_role == "component"
        }
        try:
            q = vec.transform([clean_label_low])  # type: ignore[union-attr]
            sims = cosine_similarity(q, mat)[0]
            best_sim = 0.0
            best_field: str | None = None
            for i, score in enumerate(sims):
                cand_c = concepts[c_map[i]]
                if cand_c.canonical_field not in eligible_fields:
                    continue
                if score > best_sim:
                    best_sim = float(score)
                    best_field = cand_c.canonical_field
            if best_field and best_sim >= 0.54:
                return best_field, "semantic_candidate"
        except Exception:
            pass

    return None, ""
