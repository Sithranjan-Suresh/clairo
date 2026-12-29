"""One tolerant parser for JSON that an LLM was asked to return."""
import json
import re
from typing import Optional


def _without_em_dashes(value):
    # After parsing, so that dashes written as a JSON escape are caught too.
    if isinstance(value, str):
        return value.replace("\u2014", "-")
    if isinstance(value, list):
        return [_without_em_dashes(v) for v in value]
    if isinstance(value, dict):
        return {k: _without_em_dashes(v) for k, v in value.items()}
    return value


def parse_json_object(text: Optional[str]) -> Optional[dict]:
    """Return the JSON object in `text`, or None if there isn't one.

    Copes with code fences, prose around the object, and raw newlines inside
    strings (common when the model writes a letter into a JSON field). Em dashes
    become hyphens, because the model uses them even when told not to.
    """
    if not text:
        return None
    cleaned = re.sub(r"```(?:json)?", "", text).strip()
    match = re.search(r"\{.*\}", cleaned, re.DOTALL)
    if not match:
        return None
    try:
        data = json.loads(match.group(0), strict=False)
    except ValueError:
        return None
    return _without_em_dashes(data) if isinstance(data, dict) else None


def to_percent(value) -> int:
    """Normalize a model-supplied score (85, "85%", 0.85, None) to 0-100."""
    try:
        number = float(str(value).strip().rstrip("%"))
    except (TypeError, ValueError):
        return 0
    if number != number:   # NaN
        return 0
    # The prompts ask for an integer 0-100, so only a real fraction is a ratio.
    if 0 < number < 1 or (number == 1 and isinstance(value, float)):
        number *= 100
    return int(min(100, max(0, round(number))))


def to_text(value) -> Optional[str]:
    """Coerce a model-supplied field to clean text, treating blanks as missing."""
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        value = "; ".join(str(v) for v in value if v)
    text = str(value).strip()
    return None if text.lower() in ("", "null", "none", "n/a") else text
