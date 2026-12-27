"""Optional, flag-gated Sarvam Prism (Decisions API) advisory ambiguity/negation check.

Endpoint: POST /v2/systemone via client.decisions.create(model="sarvam-prism").
Safety contract:
- Disabled by default (LC_PRISM_ENABLED=off). When off, zero provider calls occur.
- Can ONLY block or flag a new LC voice request; can NEVER approve, confirm read-back,
  initiate return, or advance permit state.
- On API error, timeout, invalid shape, or rate-limit skip, falls back cleanly to the
  existing deterministic + Sarvam-105B path (never fails open beyond deterministic rules).
- Audit metadata stores only fixed verdict categories (content=not_stored), never raw
  transcripts or raw Prism responses.
"""
import json
import math
import os
from typing import Any

MODEL = "sarvam-prism"
QUESTIONS = {
    "ambiguous": {
        "type": "noul",
        "instructions": (
            "Does this Telugu, Hindi, English, or code-mixed Line Clear (LC) request "
            "contain ambiguity, conflicting feeder or pole values, hesitation, or unclear wording?"
        ),
    },
    "negation_or_cancel": {
        "type": "noul",
        "instructions": (
            "Does this utterance express negation, refusal, a question, cancellation, "
            "or returning/giving back an existing permit instead of asking for a new Line Clear?"
        ),
    },
}


def is_enabled() -> bool:
    return os.getenv("LC_PRISM_ENABLED", "off").strip().lower() in {"1", "true", "on", "yes"}


def threshold() -> float:
    try:
        value = float(os.getenv("PRISM_THRESHOLD", "0.7"))
    except ValueError:
        return 0.7
    return max(0.5, min(value, 0.99))


def timeout_seconds() -> float:
    try:
        value = float(os.getenv("PRISM_TIMEOUT_SECONDS", "8"))
    except ValueError:
        return 8.0
    return max(2.0, min(value, 30.0))


def _read_noul(answers: Any, key: str) -> float:
    entry = answers.get(key) if isinstance(answers, dict) else None
    if entry is None:
        raise ValueError(f"missing answer: {key}")
    raw = entry.get("noul") if isinstance(entry, dict) else getattr(entry, "noul", None)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        raise ValueError(f"invalid noul value: {key}")
    val = float(raw)
    if not math.isfinite(val) or val < 0.0 or val > 1.0:
        raise ValueError(f"out-of-range noul value: {key}")
    return val


def probability_band(value: float) -> str:
    """Coarse advisory band so audit/UI never expose raw probabilities as safety scores."""
    if value >= 0.7:
        return "high"
    if value >= 0.35:
        return "medium"
    return "low"


def _safe_audit(verdict: str, reason: str | None = None,
                amb_band: str | None = None, neg_band: str | None = None) -> str:
    payload = {
        "provider": MODEL,
        "verdict": verdict,
        "content": "not_stored",
    }
    if reason:
        payload["reason"] = reason
    if amb_band:
        payload["amb_band"] = amb_band
    if neg_band:
        payload["neg_band"] = neg_band
    return json.dumps(payload, separators=(",", ":"))


def check_request(
    client: Any,
    transcript: str,
    *,
    timeout: float | None = None,
    threshold_value: float | None = None,
) -> tuple[str | None, str]:
    """Run an advisory Prism ambiguity/negation check on a voice request transcript.

    Returns (veto_action_or_None, safe_audit_json).
    Never raises; falls back to existing deterministic + 105B checks on any error.
    """
    if not is_enabled():
        return None, _safe_audit("disabled")
    if not isinstance(transcript, str) or not transcript.strip():
        return None, _safe_audit("skipped_empty")

    cutoff = threshold_value if threshold_value is not None else threshold()
    req_timeout = timeout if timeout is not None else timeout_seconds()
    try:
        response = client.decisions.create(
            model=MODEL,
            state=transcript.strip()[:500],
            questions=QUESTIONS,
            request_options={"timeout_in_seconds": req_timeout, "max_retries": 0},
        )
        answers = response.get("answers") if isinstance(response, dict) else getattr(response, "answers", None)
        if not isinstance(answers, dict):
            raise ValueError("invalid answers payload")
        amb_prob = _read_noul(answers, "ambiguous")
        neg_prob = _read_noul(answers, "negation_or_cancel")
    except Exception:
        return None, _safe_audit("unavailable_fallback")

    amb_band = probability_band(amb_prob)
    neg_band = probability_band(neg_prob)
    if amb_prob >= cutoff:
        return "prism_blocked:ambiguous", _safe_audit("ambiguous_blocked", "ambiguous", amb_band, neg_band)
    if neg_prob >= cutoff:
        return "prism_blocked:negation_or_cancel", _safe_audit("negation_blocked", "negation_or_cancel", amb_band, neg_band)
    return None, _safe_audit("clear", None, amb_band, neg_band)
