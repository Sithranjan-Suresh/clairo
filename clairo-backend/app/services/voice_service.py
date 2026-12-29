import logging

from app.services.groq_services import CHAT_MODEL, client
from app.services.llm_json import parse_json_object

logger = logging.getLogger(__name__)


class VoiceProcessingError(Exception):
    """Raised when transcription or intent parsing fails, so the route can
    return a clean error response instead of a bare 500."""


def transcribe_audio(audio_bytes: bytes, filename: str = "audio.wav") -> str:
    try:
        transcription = client.audio.transcriptions.create(
            file=(filename, audio_bytes),
            model="whisper-large-v3",
            language="en"
        )
        return transcription.text
    except Exception as exc:
        logger.exception("Voice transcription failed")
        raise VoiceProcessingError("Could not transcribe the audio. Please try again.") from exc


def parse_voice_intent(transcript: str) -> dict:
    prompt = f"""
You are a medical billing assistant. A user has spoken a command.
Extract the intent and any relevant fields from their speech.

Transcript: "{transcript}"

Return ONLY a JSON object with these fields:
{{
  "intent": one of ["score_claim", "generate_appeal", "check_analytics", "unknown"],
  "payer": extracted payer name or null,
  "cpt_codes": list of CPT codes mentioned or [],
  "documentation_notes": any documentation details mentioned or null,
  "raw_transcript": the original transcript
}}

Return ONLY the JSON. No explanation, no markdown.
"""
    try:
        response = client.chat.completions.create(
            model=CHAT_MODEL,
            task="voice_intent",
            messages=[{"role": "user", "content": prompt}],
            temperature=0
        )
        text = response.choices[0].message.content or ""
    except Exception as exc:
        logger.exception("Voice intent LLM call failed")
        raise VoiceProcessingError("The AI service is temporarily unavailable. Please try again.") from exc

    data = parse_json_object(text)
    if data is None:
        logger.warning("Voice intent JSON parse failed: %s", text[:200])
        data = {"intent": "unknown", "payer": None, "documentation_notes": None}
    codes = data.get("cpt_codes") or []
    data["cpt_codes"] = [str(c) for c in (codes if isinstance(codes, list) else [codes])]
    data["raw_transcript"] = transcript
    return data
