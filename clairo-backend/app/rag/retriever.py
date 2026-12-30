import functools
import re

from app.cache import cached
from app.config import CACHE_TTL_RETRIEVAL
from app.rag.embedder import get_embedding
from app.rag.vectorstore import collection
from app.services.payers import normalize_payer


DENIAL_QUERY_TEMPLATES = {
    "medical_necessity": (
        "medical necessity criteria clinical indications coverage requirements "
        "proven medically necessary failed conservative treatment documentation required"
    ),
    "prior_authorization": (
        "prior authorization requirements precertification approval criteria "
        "authorization required before service"
    ),
    "coding_mismatch": (
        "CPT code billing guidelines bundling rules modifier requirements "
        "separate billing reimbursement policy"
    ),
    "documentation_gap": (
        "documentation requirements clinical records physician notes "
        "supporting documentation required for coverage"
    ),
    "eligibility": (
        "eligibility coverage criteria benefit plan member coverage "
        "coordination of benefits"
    ),
    "timely_filing": (
        "timely filing deadline claim submission requirements appeal deadline"
    ),
}


# Converts raw ingestion paths like "app/data/policies/aetna_medical_necessity.pdf"
# into a human-readable label like "Aetna Medical Necessity" for display in the UI.
def clean_source_label(source: str) -> str:
    if not source:
        return "Unknown Policy"
    name = source.replace("\\", "/").split("/")[-1]
    name = re.sub(r"\.(pdf|txt|docx|doc)$", "", name, flags=re.IGNORECASE)
    name = name.replace("_", " ").replace("-", " ")
    name = re.sub(r"\s+", " ", name).strip()
    return name.title() if name else "Unknown Policy"

def build_enriched_query(payer: str, cpt: str, denial_reason: str, classification: str = None) -> str:
    # The denial reason goes first: it usually names the procedure in words, which
    # is what the embedding can match on. A bare CPT number means little to it.
    base = f"{denial_reason} CPT code {cpt} {payer} coverage policy medical necessity criteria clinical indications"

    if classification and classification in DENIAL_QUERY_TEMPLATES:
        base += " " + DENIAL_QUERY_TEMPLATES[classification]
    else:
        base += " documentation requirements coverage criteria indications"

    return base


def score_chunk_relevance(chunk_text: str, cpt: str, denial_reason: str) -> int:
    score = 0
    text_lower = chunk_text.lower()
    cpt_lower = cpt.lower()
    denial_lower = denial_reason.lower()

    if cpt_lower and cpt_lower in text_lower:
        score += 3
    if "medical necessity" in text_lower or "medically necessary" in text_lower:
        score += 3
    if "criteria" in text_lower or "indication" in text_lower:
        score += 2
    if "proven" in text_lower or "not medically necessary" in text_lower or "covered" in text_lower:
        score += 2

    for keyword in denial_lower.split():
        if len(keyword) > 4 and keyword in text_lower:
            score += 1

    boilerplate_signals = [
        "reserves the right to modify",
        "informational purposes",
        "does not constitute medical advice",
        "member specific benefit plan",
        "business associate",
        "in the event of a conflict"
    ]
    for signal in boilerplate_signals:
        if signal in text_lower:
            score -= 3

    return score


# Large enough that another insurer's policy only outranks the claim's own insurer
# when it is a much better match for the procedure.
PAYER_MATCH_BONUS = 6


@functools.lru_cache(maxsize=1)
def _index_payer_labels() -> dict:
    """{normalized payer: [labels used in the index]}. The index is read-only at runtime."""
    labels: dict = {}
    for meta in collection.get(include=["metadatas"]).get("metadatas") or []:
        label = (meta or {}).get("payer")
        if label and label not in labels.setdefault(normalize_payer(label), []):
            labels[normalize_payer(label)].append(label)
    return labels


def _search(embedding: list, limit: int, payer_labels: list | None = None) -> list:
    where = {"payer": {"$in": payer_labels}} if payer_labels else None
    results = collection.query(query_embeddings=[embedding], n_results=limit, where=where)
    documents = (results.get("documents") or [[]])[0]
    metadatas = (results.get("metadatas") or [[]])[0]
    return list(zip(documents, metadatas, strict=False))


def _retrieve_policy(payer: str, query: str, top_k: int = 3, classification: str = None, cpt: str = "", denial_reason: str = "") -> list:

    normalized_payer = normalize_payer(payer)

    if cpt or denial_reason:   # a letter with no CPT code still has a reason to search on
        enriched_query = build_enriched_query(payer, cpt, denial_reason, classification)
    else:
        enriched_query = query

    query_embedding = get_embedding(enriched_query)
    fetch_k = max(top_k * 4, 20)

    # Search the payer's own policies as well as the whole index: with one global
    # search, a payer with few documents can be crowded out by everyone else's.
    candidates = _search(query_embedding, fetch_k)
    payer_labels = _index_payer_labels().get(normalized_payer) if normalized_payer else None
    if payer_labels:
        candidates += _search(query_embedding, fetch_k, payer_labels)
    if not candidates:
        return []

    scored = []
    for doc, meta in candidates:
        chunk_payer = normalize_payer(meta.get("payer", ""))
        payer_match_bonus = PAYER_MATCH_BONUS if chunk_payer == normalized_payer else 0

        relevance_score = score_chunk_relevance(
            chunk_text=doc,
            cpt=cpt if cpt else "",
            denial_reason=denial_reason if denial_reason else ""
        ) + payer_match_bonus

        scored.append({
            "text": doc,
            "source": clean_source_label(meta.get("source", "Unknown")),
            "chunk_index": meta.get("chunk_index", 0),
            "payer": meta.get("payer", payer),
            "relevance_score": relevance_score
        })

    scored.sort(key=lambda x: x["relevance_score"], reverse=True)

    # The same passage can be indexed more than once (re-ingested PDFs, or a
    # policy that repeats a boilerplate section). Don't spend citation slots on copies.
    seen_texts: set = set()
    unique = []
    for item in scored:
        key = " ".join(item["text"].split())
        if key not in seen_texts:
            seen_texts.add(key)
            unique.append(item)

    top_results = unique[:top_k]
    for r in top_results:
        r.pop("relevance_score")

    return top_results


@cached("retrieval", CACHE_TTL_RETRIEVAL)
def _retrieve_policy_cached(payer, query, top_k, classification, cpt, denial_reason):
    return _retrieve_policy(payer, query, top_k, classification, cpt, denial_reason)


def retrieve_policy(payer: str, query: str, top_k: int = 3, classification: str = None, cpt: str = "", denial_reason: str = "") -> list:
    """Cached front door. Embedding the query and scanning the vector index is
    the slowest non-LLM step in the pipeline, and the same (payer, CPT,
    denial reason) combinations recur constantly, so identical lookups are
    served from cache (Redis if configured, in-process otherwise)."""
    return _retrieve_policy_cached(
        payer or "", query or "", top_k, classification or "", cpt or "", denial_reason or ""
    )
