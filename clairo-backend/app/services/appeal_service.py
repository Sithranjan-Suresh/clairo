import json
import logging

from app.services.groq_services import CHAT_MODEL, client
from app.services.llm_json import parse_json_object, to_percent
from app.services.payers import is_strict_payer

logger = logging.getLogger(__name__)


def generate_appeal(
    structured_claim,
    classification,
    retrieved_policies
):

    policy_text = "\n\n".join([
        f"""
SOURCE: {p['source']}
POLICY ISSUED BY: {p.get('payer') or 'Unknown'}
SECTION: Chunk {p['chunk_index']}

CONTENT:
{p['text']}
"""
        for p in retrieved_policies
    ])

    prompt = f"""
You are a senior revenue cycle management specialist writing a formal insurance appeal letter on behalf of a healthcare provider.

TONE RULES (CRITICAL):
- Professional, administrative, and evidence-based. Not aggressive or consumer-facing
- Never say "we demand". Say "we respectfully request"
- Never hedge: no "may be", "could be", "it appears", "although X is not listed"
- State medical necessity as established fact grounded in claim data and policy
- Write in plain, direct sentences. Do not use em dashes

ANTI-HALLUCINATION RULES (CRITICAL):
- ONLY reference clinical facts explicitly present in the CLAIM DATA below
- DO NOT invent MRI findings, symptom descriptions, treatment history, or clinical details not in the claim
- DO NOT invent policy names or coverage criteria not in the retrieved evidence
- If a policy was issued by a different insurer than the claim's payer, name that insurer and cite it only as
  supporting reference. Never present it as the payer's own policy
- If clinical documentation is absent, write: "Additional supporting documentation, including [imaging reports / therapy records / physician notes], is available upon request"
- Every factual claim must trace back to CLAIM DATA or RETRIEVED POLICY EVIDENCE

LETTER STRUCTURE (follow this exactly):
1. Header block: RE: Appeal of Denied Claim, Patient ID, Date of Service, CPT Code, Payer
2. Opening paragraph: identify the denied service and state you are appealing
3. Policy Evidence section: quote the relevant retrieved policy language inline with source name
4. Clinical Rationale section: argue medical necessity using ONLY facts from the claim data
5. Closing paragraph: formally request reconsideration and reversal
6. Sign-off: "Sincerely, [Provider Name / Billing Department]"

RETURN ONLY VALID JSON. No preamble, no markdown outside the JSON.

FORMAT:

{{
  "appeal_letter": "",
  "confidence_score": 85,
  "confidence_rationale": ""
}}

The appeal_letter value must use \\n for line breaks to preserve structure.
confidence_score must be an integer between 0 and 100.

CLAIM DATA:
{json.dumps(structured_claim, indent=2)}

DENIAL CLASSIFICATION:
{classification}

RETRIEVED POLICY EVIDENCE:
{policy_text}
"""

    try:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            task="appeal_generation",
            messages=[
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            temperature=0.2
        )
        content = response.choices[0].message.content
    except Exception as exc:
        logger.warning("Appeal generation LLM call failed: %s", exc)
        return {
            "appeal_letter": "Unable to generate the appeal letter because the AI model call failed. "
            "Please retry or review the claim manually.",
            "confidence_score": 0,
            "confidence_rationale": "AI generation unavailable. Manual review recommended.",
            "generation_failed": True,
        }

    logger.debug("Appeal raw LLM output: %s", content)

    result = safe_json_parse(content)

    result["confidence_score"] = to_percent(result.get("confidence_score"))
    return result


def safe_json_parse(text: str):
    data = parse_json_object(text)
    letter = data.get("appeal_letter") if data else None
    if not isinstance(letter, str) or not letter.strip():
        return {
            "appeal_letter": "Failed to generate appeal.",
            "confidence_score": 0,
            "confidence_rationale": "The AI response could not be read. Please try again.",
            "generation_failed": True,
        }
    return data


def get_appeal_viability(confidence_score: int, classification: str, payer: str) -> dict:

    """Adjust the letter's confidence score for payer and denial type.

    A rule of thumb for triage, not a prediction: CLAIRO has no outcome data.
    """
    strong_categories = {"medical_necessity", "documentation_gap", "coding_mismatch"}
    weak_categories = {"timely_filing", "eligibility"}

    score = confidence_score
    reasons = []

    if is_strict_payer(payer):
        score -= 10
        reasons.append(f"{payer} is treated as a stricter payer (-10).")
    if classification in strong_categories:
        score += 5
        reasons.append("This denial type can usually be answered with records or corrected codes (+5).")
    elif classification in weak_categories:
        score -= 15
        reasons.append("Filing-deadline and eligibility denials are harder to reverse with clinical evidence (-15).")

    score = max(0, min(score, 100))

    if score >= 70:
        strength, advice = "Strong", "Check the citations, then send."
    elif score >= 45:
        strength, advice = "Moderate", "More supporting records would strengthen the appeal."
    else:
        strength, advice = "Weak", "Gather more clinical records before sending."

    return {
        "appeal_strength": strength,
        "appeal_strength_score": score,
        "appeal_strength_rationale": " ".join([*reasons, advice]),
    }
