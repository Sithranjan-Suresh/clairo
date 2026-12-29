from unittest.mock import MagicMock, patch

import pytest

from app.services.appeal_service import generate_appeal, get_appeal_viability, safe_json_parse
from app.services.llm_json import to_percent


def test_safe_json_parse_handles_code_fences():
    text = '```json\n{"appeal_letter": "hi", "confidence_score": 80}\n```'
    result = safe_json_parse(text)
    assert result["appeal_letter"] == "hi"
    assert result["confidence_score"] == 80


def test_safe_json_parse_falls_back_on_garbage():
    result = safe_json_parse("not json at all")
    assert result["confidence_score"] == 0
    assert "Failed" in result["appeal_letter"]


def test_appeal_viability_strong_case():
    result = get_appeal_viability(90, "medical_necessity", "Aetna")
    assert result["appeal_strength"] == "Strong"
    assert result["appeal_strength_score"] > 90  # medical_necessity gets a +5 bonus


def test_appeal_viability_strict_payer_penalty():
    strict = get_appeal_viability(80, "medical_necessity", "UHC")
    lenient = get_appeal_viability(80, "medical_necessity", "Aetna")
    assert strict["appeal_strength_score"] < lenient["appeal_strength_score"]


def test_appeal_viability_weak_category_and_score_clamped_to_range():
    result = get_appeal_viability(5, "timely_filing", "UHC")
    assert result["appeal_strength"] == "Weak"
    assert 0 <= result["appeal_strength_score"] <= 100


@pytest.mark.parametrize("raw,expected", [
    (85, 85), ("85", 85), ("85%", 85), (0.85, 85), (1.0, 100), (1, 1), (None, 0), ("high", 0), (250, 100),
])
def test_confidence_score_formats(raw, expected):
    assert to_percent(raw) == expected


def _reply(text):
    return MagicMock(choices=[MagicMock(message=MagicMock(content=text))])


@patch("app.services.appeal_service.client")
def test_letter_with_raw_newlines_and_surrounding_prose_is_accepted(mock_client):
    mock_client.chat.completions.create.return_value = _reply(
        'Here is the letter:\n{"appeal_letter": "Dear UHC,\nPlease reconsider.", "confidence_score": "80%"}'
    )
    result = generate_appeal({"payer": "UHC"}, "medical_necessity", [])
    assert result["appeal_letter"] == "Dear UHC,\nPlease reconsider." and result["confidence_score"] == 80
    assert not result.get("generation_failed")


@patch("app.services.appeal_service.client")
@pytest.mark.parametrize("content", [None, "", "[]", '{"confidence_score": 90}'])
def test_unusable_model_output_is_a_retryable_failure(mock_client, content):
    mock_client.chat.completions.create.return_value = _reply(content)
    assert generate_appeal({}, "eligibility", [])["generation_failed"] is True


def test_strict_payer_rule_matches_full_names():
    assert get_appeal_viability(80, "x", "UnitedHealthcare")["appeal_strength_score"] == 70


def test_viability_makes_no_unsupported_claims():
    text = str(get_appeal_viability(90, "medical_necessity", "Aetna"))
    assert "of 5" not in text and "AHA" not in text


def test_model_em_dashes_never_reach_the_letter():
    raw = '{"appeal_letter": "Therapy failed \u2014 twice.", "confidence_rationale": "Good \\u2014 cited."}'
    parsed = safe_json_parse(raw)
    assert "\u2014" not in parsed["appeal_letter"] + parsed["confidence_rationale"]
