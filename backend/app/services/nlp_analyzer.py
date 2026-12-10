"""Module E: Financial Language, Semantic Similarity, and Linguistic Anomaly analyzer."""

from dataclasses import dataclass, field
import re
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.core.config import settings
from app.core.logging_config import logger
from app.services.section_classifier import IdentifiedSection
from app.services.text_comparator import SentenceItem, extract_sentences_with_pages


@dataclass
class NLPSignal:
    """Structured linguistic warning signal."""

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


RISK_LEXICONS: dict[str, tuple[str, float, list[re.Pattern[str]]]] = {
    "liquidity_stress": (
        "Liquidity Stress & Cash Crunch Language",
        20.0,
        [
            re.compile(r"\bliquidity\s+(?:stress|crunch|tightness|mismatch|constraints?|pressure)\b", re.I),
            re.compile(r"\basset[- ]liability\s+mismatch\b", re.I),
            re.compile(r"\bshort[- ]term\s+funding\s+(?:constraints?|squeeze|disruption)\b", re.I),
            re.compile(r"\bworking\s+capital\s+(?:stress|deficit|shortfall)\b", re.I),
        ],
    ),
    "defaults_delays": (
        "Debt Servicing Defaults & Delayed Payments",
        26.0,
        [
            re.compile(r"\bdefault(?:s|ed|ing)?\s+(?:in|on)\s+(?:repayment|interest|principal|ncds?|commercial\s+paper|dues)\b", re.I),
            re.compile(r"\bdelay(?:s|ed)?\s+(?:in\s+)?(?:servicing|repayment|payments?\s+(?:of|on))\s+(?:interest|principal|debt|dues|salaries|non[- ]convertible|ncds?)\b", re.I),
            re.compile(r"\boverdue\s+(?:borrowings|installments|dues|payables)\b", re.I),
            re.compile(r"\brating\s+downgrade(?:d|s)?\b", re.I),
        ],
    ),
    "debt_restructuring": (
        "Debt Restructuring / Moratorium / Resolution Plan",
        22.0,
        [
            re.compile(r"\bdebt\s+(?:restructuring|resolution\s+plan|realignment|recapitali[sz]ation)\b", re.I),
            re.compile(r"\binter[- ]creditor\s+agreement\b", re.I),
            re.compile(r"\bone[- ]time\s+restructuring\b", re.I),
            re.compile(r"\binsolvency\s+(?:and\s+bankruptcy|proceedings|petition)\b", re.I),
        ],
    ),
    "regulatory_investigation": (
        "Regulatory Inquiries, Inspections & Enforcement",
        22.0,
        [
            re.compile(r"\b(?:sebi|rbi|sfio|enforcement\s+directorate|mca)\s+(?:inspection|investigation|inquiry|show[- ]cause|directive|restriction)\b", re.I),
            re.compile(r"\bforensic\s+audit\b", re.I),
            re.compile(r"\bregulatory\s+(?:non[- ]compliance|action|stricture|scrutiny)\b", re.I),
        ],
    ),
    "material_uncertainty": (
        "Material Uncertainty & Going Concern Hedging",
        22.0,
        [
            re.compile(r"\bmaterial\s+uncertainty\b", re.I),
            re.compile(r"\bgoing\s+concern\b", re.I),
            re.compile(r"\bability\s+to\s+meet\s+(?:its\s+)?(?:financial\s+)?obligations\b", re.I),
        ],
    ),
    "internal_control_weakness": (
        "Internal Control & Governance Weaknesses",
        18.0,
        [
            re.compile(r"\binternal\s+(?:financial\s+)?control\s+(?:weakness|deficienc|lapse)\b", re.I),
            re.compile(r"\bresignation\s+of\s+(?:auditor|statutory\s+auditor|independent\s+director|cfo|chief\s+financial\s+officer|key\s+managerial\s+personnel)\b", re.I),
            re.compile(r"\badt[- ]?3\b.*\bresignation\b|\bwhistle[- ]?blower\b", re.I),
        ],
    ),
    "liquidity_refinancing": (
        "Liquidity Strain & Debt Refinancing Risk",
        20.0,
        [
            re.compile(r"\brefinancing\s+(?:risk|challenge|uncertainty|pressure)\b", re.I),
            re.compile(r"\brollover\s+(?:risk|of\s+(?:commercial\s+paper|short[- ]term\s+debt|ncds?))\b", re.I),
            re.compile(r"\bunutili[sz]ed\s+(?:credit\s+lines?|working\s+capital)\s+(?:exhausted|insufficient|frozen|recalled)\b", re.I),
        ],
    ),
    "asset_impairment": (
        "Asset, Goodwill & Investment Impairment",
        18.0,
        [
            re.compile(r"\bimpairment\s+(?:loss|charge|write[- ]?down)\s+(?:of|on)\s+(?:goodwill|intangible|property|investment|subsidiary|assets)\b", re.I),
            re.compile(r"\bwrite[- ]?off\s+of\s+(?:bad\s+debts|advances|inter[- ]corporate|investments)\b", re.I),
        ],
    ),
    "capital_adequacy_solvency": (
        "Regulatory Capital Adequacy / Solvency Ratio Stress",
        22.0,
        [
            re.compile(r"\b(?:crar|capital\s+to\s+risk[- ]weighted\s+assets|tier[- ]?1\s+capital|solvency\s+ratio)\b.*\b(?:below|breach|declined|deficit|minimum\s+regulatory|prompt\s+corrective\s+action)\b", re.I),
            re.compile(r"\b(?:usfda\s+(?:warning\s+letter|import\s+alert|official\s+action\s+indicated)|rera\s+(?:penalty|order|non[- ]compliance))\b", re.I),
        ],
    ),
}

BENIGN_NEGATION_RE = re.compile(
    r"\b(?:no\s+defaults?|zero\s+defaults?|no\s+delay|no\s+regulatory\s+action|no\s+forensic|no\s+material\s+uncertainty|comfortable\s+liquidity|"
    r"no\s+whistle[- ]?blower\s+complaint|complied\s+with\s+(?:all\s+)?applicable\s+(?:crar|solvency|regulatory)|"
    r"in\s+the\s+ordinary\s+course\s+of\s+business\s+and\s+(?:at\s+)?arm['’]?s\s+length)\b",
    re.I,
)

_EMBEDDER_CACHE: dict[str, object | None] = {"model": None, "attempted": False}


def _get_sentence_embedder():
    """Lazily load SentenceTransformer only if already cached locally; otherwise use TF-IDF immediately."""
    if not settings.enable_dense_embeddings:
        return None
    if _EMBEDDER_CACHE["attempted"]:
        return _EMBEDDER_CACHE["model"]
    _EMBEDDER_CACHE["attempted"] = True

    from pathlib import Path
    import os

    hf_home = Path(os.environ.get("HF_HOME", str(Path.home() / ".cache" / "huggingface")))
    model_slug = settings.sentence_transformer_model
    if "/" not in model_slug:
        model_slug = f"sentence-transformers/{model_slug}"
    cache_dir_name = "models--" + model_slug.replace("/", "--")
    if not (hf_home / "hub" / cache_dir_name).exists():
        logger.info("Local cache for %s not found; using fast TF-IDF cosine similarity.", model_slug)
        _EMBEDDER_CACHE["model"] = None
        return None

    try:
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(settings.sentence_transformer_model, local_files_only=True)
        _EMBEDDER_CACHE["model"] = model
        return model
    except Exception as exc:
        logger.info("SentenceTransformer local cache unavailable (%s); using TF-IDF cosine similarity.", exc)
        _EMBEDDER_CACHE["model"] = None
        return None


def compute_semantic_novelty(
    prev_sentences: list[SentenceItem],
    curr_sentences: list[SentenceItem],
) -> tuple[float, list[tuple[SentenceItem, float]], str]:
    """Measure semantic shift and return lowest-similarity newly introduced current sentences.

    Uses SentenceTransformer cosine similarity when cached locally, otherwise falls back
    deterministically to scikit-learn TF-IDF cosine similarity.
    """
    if not prev_sentences or not curr_sentences:
        return 0.0, [], "none"

    prev_texts = [s.text for s in prev_sentences[:150]]
    curr_texts = [s.text for s in curr_sentences[:150]]

    embedder = _get_sentence_embedder()
    backend_used = "tfidf"
    if embedder is not None:
        try:
            prev_emb = embedder.encode(prev_texts, normalize_embeddings=True, show_progress_bar=False)
            curr_emb = embedder.encode(curr_texts, normalize_embeddings=True, show_progress_bar=False)
            sim_matrix = np.matmul(curr_emb, prev_emb.T)
            backend_used = "sentence_transformers"
        except Exception:
            sim_matrix = None
    else:
        sim_matrix = None

    if sim_matrix is None:
        vec = TfidfVectorizer(ngram_range=(1, 2), min_df=1, stop_words="english")
        all_docs = prev_texts + curr_texts
        tfidf = vec.fit_transform(all_docs)
        prev_mat = tfidf[: len(prev_texts)]
        curr_mat = tfidf[len(prev_texts) :]
        sim_matrix = cosine_similarity(curr_mat, prev_mat)
        backend_used = "tfidf"

    max_sims = sim_matrix.max(axis=1)
    novel_pairs: list[tuple[SentenceItem, float]] = []
    for item, sim_val in zip(curr_sentences[: len(max_sims)], max_sims):
        novel_pairs.append((item, float(sim_val)))

    # Mean novelty = 1 - mean(max_sim)
    mean_sim = float(np.mean(max_sims)) if len(max_sims) else 1.0
    novel_pairs.sort(key=lambda pair: pair[1])
    return round(max(0.0, 1.0 - mean_sim), 3), novel_pairs, backend_used


def analyze_financial_language(
    prev_sections: dict[str, IdentifiedSection],
    curr_sections: dict[str, IdentifiedSection],
) -> tuple[float, list[NLPSignal], dict]:
    """Detect distressed management tone shifts, new negative risk disclosures, and softened warnings."""
    target_keys = ("md_and_a", "corporate_governance", "independent_auditors_report", "notes_to_accounts")
    prev_sents: list[SentenceItem] = []
    curr_sents: list[SentenceItem] = []

    for key in target_keys:
        if key in prev_sections:
            prev_sents.extend(extract_sentences_with_pages(prev_sections[key].text_content, prev_sections[key].start_page))
        if key in curr_sections:
            curr_sents.extend(extract_sentences_with_pages(curr_sections[key].text_content, curr_sections[key].start_page))

    if not curr_sents:
        return 0.0, [], {"semantic_backend": "none", "semantic_drift": 0.0, "risk_density_delta": 0.0}

    signals: list[NLPSignal] = []
    raw_score = 0.0
    prev_total_hits = 0
    curr_total_hits = 0

    for _key, (label, weight, patterns) in RISK_LEXICONS.items():
        prev_hits = [
            s for s in prev_sents if not BENIGN_NEGATION_RE.search(s.text) and any(p.search(s.text) for p in patterns)
        ]
        curr_hits = [
            s for s in curr_sents if not BENIGN_NEGATION_RE.search(s.text) and any(p.search(s.text) for p in patterns)
        ]
        prev_total_hits += len(prev_hits)
        curr_total_hits += len(curr_hits)

        if curr_hits and (len(prev_hits) == 0 or len(curr_hits) > len(prev_hits)):
            is_new = len(prev_hits) == 0
            contrib = weight if is_new else round(weight * 0.65, 2)
            raw_score += contrib
            top_curr = curr_hits[0]
            top_prev = prev_hits[0] if prev_hits else None

            signals.append(
                NLPSignal(
                    title=f"{'Newly Introduced' if is_new else 'Expanded'} {label}",
                    severity="high" if weight >= 22.0 and is_new else "moderate",
                    previous_observation=top_prev.text[:220] if top_prev else "No matching risk disclosure found in prior year.",
                    current_observation=top_curr.text[:250],
                    evidence_snippet=top_curr.text[:380],
                    page_number=top_curr.page_number,
                    previous_page_number=top_prev.page_number if top_prev else None,
                    change_explanation=(
                        f"Risk language hits for '{label}' moved from {len(prev_hits)} in the prior year to {len(curr_hits)} in the current year."
                    ),
                    score_contribution=contrib,
                    score_reason=f"Lexical risk escalation ({len(prev_hits)} -> {len(curr_hits)} matches).",
                    confidence_level="high" if is_new else "medium",
                    alternative_explanations=[
                        "Enhanced SEBI LODR risk-factor transparency without immediate cash-flow impairment.",
                        "Macro-economic or sector-wide commentary addressing industry credit conditions.",
                    ],
                )
            )
        elif prev_hits and not curr_hits:
            # Removed/softened prior-year risk disclosure
            contrib = 10.0
            raw_score += contrib
            top_prev = prev_hits[0]
            signals.append(
                NLPSignal(
                    title=f"Removed or Softened Disclosure: {label}",
                    severity="moderate",
                    previous_observation=top_prev.text[:240],
                    current_observation="Previously flagged risk language did not recur in matched current-year sections.",
                    evidence_snippet=top_prev.text[:380],
                    page_number=None,
                    previous_page_number=top_prev.page_number,
                    change_explanation="Prior-year risk wording was removed or replaced; verify whether underlying risk resolved or disclosure was softened.",
                    score_contribution=contrib,
                    score_reason="Disappearance of prior-year risk disclosure warrants verification.",
                    confidence_level="low",
                    alternative_explanations=[
                        "Underlying dispute, facility, or compliance matter was genuinely resolved during the fiscal year.",
                        "Disclosure relocated to an Annex or Board's Report subsection outside matched text.",
                    ],
                )
            )

    semantic_drift, novel_pairs, backend_used = compute_semantic_novelty(prev_sents, curr_sents)
    risk_novel = [
        (item, sim)
        for item, sim in novel_pairs
        if sim < 0.35 and any(any(p.search(item.text) for p in pats) for _, _, pats in RISK_LEXICONS.values())
    ]

    if semantic_drift >= 0.45 and risk_novel:
        top_item, top_sim = risk_novel[0]
        contrib = 12.0
        raw_score += contrib
        signals.append(
            NLPSignal(
                title="High Semantic Narrative Shift in Risk Disclosures",
                severity="moderate",
                previous_observation="Prior narrative exhibited substantially different semantic framing.",
                current_observation=top_item.text[:250],
                evidence_snippet=top_item.text[:380],
                page_number=top_item.page_number,
                previous_page_number=None,
                change_explanation=(
                    f"Semantic drift across MD&A/Governance/Notes measured {semantic_drift:.2f} (1 - mean cosine similarity) "
                    f"with low-similarity risk sentence (sim={top_sim:.2f})."
                ),
                score_contribution=contrib,
                score_reason=f"Semantic novelty ({semantic_drift:.2f}) paired with newly framed risk disclosure.",
                confidence_level="medium",
                alternative_explanations=[
                    "New CEO/MD&A authorship style or annual report restructuring.",
                    "Industry outlook rewrite reflecting macro regulatory developments.",
                ],
            )
        )

    prev_density = prev_total_hits / max(len(prev_sents), 1)
    curr_density = curr_total_hits / max(len(curr_sents), 1)
    nlp_meta = {
        "semantic_backend": backend_used,
        "semantic_drift": semantic_drift,
        "prev_risk_hits": prev_total_hits,
        "curr_risk_hits": curr_total_hits,
        "risk_density_delta": round(curr_density - prev_density, 4),
    }
    return round(min(100.0, raw_score), 2), signals, nlp_meta
