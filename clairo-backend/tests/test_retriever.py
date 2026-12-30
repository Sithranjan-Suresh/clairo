import pytest

from app.rag.retriever import (
    clean_source_label,
    normalize_payer,
    score_chunk_relevance,
)


def test_normalize_payer_handles_case_spacing_and_punctuation():
    assert normalize_payer("UnitedHealthCare") == "uhc"
    assert normalize_payer("United Health Care") == "uhc"
    assert normalize_payer("Blue Cross Blue Shield") == "bcbs"
    assert normalize_payer("Anthem") == "bcbs"
    assert normalize_payer("Cigna Healthspring") == "cigna"


def test_normalize_payer_unknown_passes_through_normalized():
    assert normalize_payer("SomeRandomPayer") == "somerandompayer"


def test_clean_source_label_strips_path_extension_and_underscores():
    assert clean_source_label("app/data/policies/aetna_medical_necessity.pdf") == "Aetna Medical Necessity"
    assert clean_source_label("") == "Unknown Policy"
    assert clean_source_label(None) == "Unknown Policy"


def test_score_chunk_relevance_rewards_clinical_signal():
    strong = score_chunk_relevance(
        "This procedure is medically necessary based on clinical criteria for CPT 29881.",
        cpt="29881",
        denial_reason="medical necessity",
    )
    weak = score_chunk_relevance(
        "This document is for informational purposes only and does not constitute medical advice.",
        cpt="29881",
        denial_reason="medical necessity",
    )
    assert strong > weak


def test_retrieval_does_not_waste_citation_slots_on_duplicate_chunks():
    from unittest.mock import patch

    from app.rag import retriever

    dup = "Prior authorization is required for arthroscopic procedures."
    fake = {
        "documents": [[dup, dup, "Different criterion about physical therapy.", dup]],
        "metadatas": [[{"payer": "AETNA", "source": "a.pdf", "chunk_index": i} for i in range(4)]],
    }
    with patch.object(retriever.collection, "query", return_value=fake), \
         patch.object(retriever, "get_embedding", return_value=[0.0]):
        results = retriever._retrieve_policy("Aetna", "q", top_k=3)
    assert [r["text"] for r in results].count(dup) == 1
    assert len(results) == 2


@pytest.mark.parametrize("name,key", [
    ("UnitedHealthcare Community Plan of Texas", "uhc"), ("BCBS_TX", "bcbs"),
    ("Blue Cross and Blue Shield of Texas", "bcbs"), ("ARKANSAS_BCBS", "arkansas_bcbs"),
    ("Arkansas Blue Cross Blue Shield", "arkansas_bcbs"), ("Aetna Medicare Advantage", "aetna"),
    ("Kaiser Permanente", "kaiser"), ("United American Insurance", "united american insurance"),
    (None, ""),
])
def test_normalize_payer_real_world_names(name, key):
    assert normalize_payer(name) == key


def test_claims_own_payer_policy_beats_other_insurers(monkeypatch):
    from app.rag import retriever

    generic = "Medically necessary criteria: covered when proven and documented."
    own = "Knee arthroscopy is covered when conservative care has failed."

    def query(query_embeddings, n_results, where=None):
        if where:
            assert where == {"payer": {"$in": ["UHC"]}}
            return {"documents": [[own]], "metadatas": [[{"payer": "UHC", "source": "uhc.pdf"}]]}
        return {"documents": [[generic]], "metadatas": [[{"payer": "AETNA", "source": "a.pdf"}]]}

    monkeypatch.setattr(retriever, "_index_payer_labels", lambda: {"uhc": ["UHC"]})
    monkeypatch.setattr(retriever, "get_embedding", lambda _t: [0.0])
    monkeypatch.setattr(retriever.collection, "query", query)
    hits = retriever._retrieve_policy("UnitedHealthcare", "", 2, "medical_necessity", "29881", "knee")
    assert [h["payer"] for h in hits] == ["UHC", "AETNA"]
