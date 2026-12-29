import logging
import re

from app.services.groq_services import CHAT_MODEL, client
from app.services.llm_json import parse_json_object, to_text

logger = logging.getLogger(__name__)


# -----------------------------
# MAIN FUNCTION
# -----------------------------
def extract_claim_data(raw_text: str):
    """
    Takes raw PDF text and extracts structured insurance claim data using Groq LLM.
    Returns a safe JSON dictionary (never crashes API).
    """

    prompt = f"""
You are a strict medical claim extraction engine.

Your job is to extract structured data from insurance denial documents.

RULES:
- Output ONLY valid JSON
- NO explanations
- NO markdown
- NO code blocks
- NO extra text before or after JSON

Return EXACTLY this JSON schema:

{{
  "payer": null,
  "patient_id": null,
  "cpt_codes": [],
  "denial_reason": null,
  "billed_amount": null,
  "denied_amount": null,
  "service_date": null
}}

IMPORTANT RULES:
- If a field is missing, use null
- CPT codes must be an array of strings
- Amounts should be strings (not floats) if uncertain

DOCUMENT TEXT:
{raw_text}
"""

    try:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            task="extraction",
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0
        )

        content = response.choices[0].message.content

        logger.debug("Extraction raw LLM output: %s", content)

        return safe_json_parse(content)

    except Exception as e:
        return {
            "payer": None,
            "patient_id": None,
            "cpt_codes": [],
            "denial_reason": None,
            "billed_amount": None,
            "denied_amount": None,
            "service_date": None,
            "error": f"LLM call failed: {str(e)}"
        }


# -----------------------------
# SAFE JSON PARSER
# -----------------------------
def safe_json_parse(text: str):
    """
    Cleans and parses LLM output safely.
    Prevents crashes from malformed JSON or unexpected field types.
    """
    if not text:
        return fallback_error("Empty LLM response")
    data = parse_json_object(text)
    if data is None:
        return fallback_error("Invalid JSON format from LLM")

    codes = data.get("cpt_codes") or []
    if not isinstance(codes, list):
        codes = re.split(r"[,;\s]+", str(codes))
    fields = ("payer", "patient_id", "denial_reason", "billed_amount", "denied_amount", "service_date")
    return {
        **{name: to_text(data.get(name)) for name in fields},
        "cpt_codes": [str(c).strip() for c in codes if c and str(c).strip()],
    }


# -----------------------------
# FALLBACK RESPONSE
# -----------------------------
def fallback_error(reason: str):
    return {
        "payer": None,
        "patient_id": None,
        "cpt_codes": [],
        "denial_reason": None,
        "billed_amount": None,
        "denied_amount": None,
        "service_date": None,
        "error": reason
    }
