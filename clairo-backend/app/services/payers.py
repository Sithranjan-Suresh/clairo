"""Payer names, as they appear on real letters, mapped to one key per insurer."""
import re
from typing import Optional

# Checked in order: regional Blue plans must come before the generic BCBS rule,
# and Medicare last so "Aetna Medicare Advantage" stays Aetna.
_PATTERNS = [
    ("arkansas_bcbs", r"arkansas (bcbs|blue)"),
    ("excellus_bcbs", r"excellus"),
    ("chpw", r"chpw|community health plan of wa"),
    ("centene", r"centene|health net"),
    ("florida_medicaid", r"florida medicaid"),
    ("uhc", r"\buhc\b|\buhg\b|united ?health|^united$"),
    ("aetna", r"\baetna\b|\bcvs health\b"),
    ("cigna", r"\bcigna\b|\bevernorth\b"),
    ("humana", r"\bhumana\b"),
    ("bcbs", r"\bbcbs|blue ?cross|blue ?shield|\banthem\b|\belevance\b"),
    ("molina", r"\bmolina\b"),
    ("kaiser", r"\bkaiser\b"),
    ("medicare", r"\bmedicare\b"),
]

_STRICT = re.compile(r"\banthem\b|\belevance\b")


def _clean(payer: Optional[str]) -> str:
    key = re.sub(r"[_\-/]+", " ", (payer or "").lower())
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", key)).strip()


def normalize_payer(payer: Optional[str]) -> str:
    key = _clean(payer)
    for canonical, pattern in _PATTERNS:
        if re.search(pattern, key):
            return canonical
    return key


def is_strict_payer(payer: Optional[str]) -> bool:
    return normalize_payer(payer) in ("uhc", "cigna") or bool(_STRICT.search(_clean(payer)))
