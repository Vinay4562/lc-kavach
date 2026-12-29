"""Sarvam Dictate (POST /v2/dictate) operator-only advisory shift-log voice notes.

Verified against official docs (https://docs.sarvam.ai/api-reference/dictate/clip)
and the installed sarvamai 0.1.52 SDK (`client.dictate.transcribe`).

Safety invariants:
- Flag-gated by LC_DICTATE_ENABLED (default off).
- Operator role only; server-side SARVAM_API_KEY only.
- Audio bytes are validated and processed strictly in memory; never persisted.
- Dictate output is editable draft text only; it NEVER reads or changes LC permit state.
- Audit rows log category and provider metadata only (`content=not_stored`).
"""
from __future__ import annotations

import os
from typing import Any

from sarvamai import SarvamAI

from rules import CREW, FEEDERS
from security import wav_problem

ENDPOINT = "POST /v2/dictate"
MODEL_LABEL = "dictate-v1"
SUPPORTED_LANGUAGES = {
    "auto": "Auto detect",
    "en-IN": "English (India)",
    "te-IN": "Telugu",
    "hi-IN": "Hindi",
}
SUPPORTED_MODES = {
    "codemix": "Code-mix (native + English terms)",
    "transcribe": "Native script (clean)",
    "translit": "Romanized (Latin letters)",
    "verbatim": "Verbatim (no filler removal)",
}
ALLOWED_EXTENSIONS = {".wav", ".webm", ".ogg", ".opus", ".mp4", ".m4a", ".mp3", ".flac", ".aac"}
FORMAT_CANONICAL_NAME = {
    "wav": "note.wav",
    "webm": "note.webm",
    "ogg": "note.ogg",
    "mp4": "note.m4a",
    "mp3": "note.mp3",
    "flac": "note.flac",
}
FORMAT_MIME = {
    "wav": "audio/wav",
    "webm": "audio/webm",
    "ogg": "audio/ogg",
    "mp4": "audio/mp4",
    "mp3": "audio/mpeg",
    "flac": "audio/flac",
}
EXT_TO_FORMAT = {
    ".wav": "wav",
    ".webm": "webm",
    ".ogg": "ogg",
    ".opus": "ogg",
    ".mp4": "mp4",
    ".m4a": "mp4",
    ".mp3": "mp3",
    ".flac": "flac",
    ".aac": "mp4",
}
MIME_TO_FORMAT = {
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/webm": "webm",
    "video/webm": "webm",
    "audio/ogg": "ogg",
    "application/ogg": "ogg",
    "audio/opus": "ogg",
    "audio/mp4": "mp4",
    "audio/x-m4a": "mp4",
    "audio/m4a": "mp4",
    "audio/aac": "mp4",
    "video/mp4": "mp4",
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/flac": "flac",
    "audio/x-flac": "flac",
}
MAX_SECONDS = 30
MAX_NOTE_CHARS = 2000
STYLE_RULES = (
    "Write clear, concise electrical substation shift-log notes. "
    "Write numbers, feeder numbers, and pole identifiers as digits."
)


class DictateValidationError(Exception):
    """Client upload or parameter failed validation before calling Sarvam."""

    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status


class DictateUnavailable(Exception):
    """Provider disabled, unconfigured, quota-limited, timed out, or failed safely."""

    def __init__(self, status: int, code: str, detail: str):
        super().__init__(detail)
        self.status = status
        self.code = code


def is_enabled() -> bool:
    return os.getenv("LC_DICTATE_ENABLED", "off").strip().lower() in {"1", "true", "on", "yes"}


def max_bytes() -> int:
    try:
        val = int(os.getenv("MAX_DICTATE_BYTES", "2000000"))
    except ValueError:
        val = 2_000_000
    return max(50_000, min(val, 10_000_000))


def timeout_seconds() -> float:
    try:
        val = float(os.getenv("DICTATE_TIMEOUT_SECONDS", "20"))
    except ValueError:
        val = 20.0
    return max(5.0, min(val, 45.0))


def pinned_model() -> str | None:
    raw = os.getenv("DICTATE_MODEL", "").strip()
    return raw or None


def build_domain_vocabulary() -> list[dict[str, Any]]:
    """Build Sarvam Dictate vocabulary entries from synthetic substation domain terms.

    All sounds_like forms are strictly unique across distinct words so the request
    never triggers Sarvam's HTTP 400 duplicate sounds_like validation error.
    """
    entries: list[dict[str, Any]] = []
    seen_words: set[str] = set()
    seen_sounds: set[str] = set()

    def add(word: str, sounds_like: list[str] | None = None, description: str | None = None):
        w = word.strip()
        if not w or w.lower() in seen_words:
            return
        seen_words.add(w.lower())
        item: dict[str, Any] = {"word": w}
        if sounds_like:
            clean_sounds = []
            for s in sounds_like[:5]:
                sc = s.strip()
                if sc and sc.lower() not in seen_sounds and sc.lower() != w.lower():
                    seen_sounds.add(sc.lower())
                    clean_sounds.append(sc)
            if clean_sounds:
                item["sounds_like"] = clean_sounds
        if description:
            item["description"] = description[:200]
        entries.append(item)

    for fid, aliases in sorted(FEEDERS.items()):
        canonical = aliases[0].capitalize()
        add(canonical, description=f"Synthetic feeder #{fid} name")
    for crew_name in CREW:
        add(crew_name, description="Synthetic field crew member")
    for term, sounds, desc in (
        ("LC", ["L C", "elsee"], "Line Clear permit abbreviation"),
        ("Line Clear", None, "Substation permit workflow name"),
        ("earthing", ["arthing"], "Safety earthing procedure term"),
        ("testing", None, "Line voltage testing procedure term"),
        ("isolation", None, "Electrical isolation procedure term"),
        ("feeder", None, "Distribution feeder line"),
        ("pole", None, "Line pole or section identifier"),
        ("read-back", ["readback"], "Exact confirmation repeat step"),
        ("substation", None, "Electrical substation facility"),
        ("permit", None, "Line Clear workflow permit"),
    ):
        add(term, sounds, desc)
    return entries


def vocabulary_summary() -> list[str]:
    return [entry["word"] for entry in build_domain_vocabulary()]


def _sniff_format(data: bytes) -> str | None:
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if len(data) >= 4 and data[:4] == b"\x1a\x45\xdf\xa3":
        return "webm"
    if len(data) >= 4 and data[:4] == b"OggS":
        return "ogg"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "mp4"
    if len(data) >= 4 and data[:4] == b"fLaC":
        return "flac"
    if len(data) >= 3 and (data[:3] == b"ID3" or (data[0] == 0xFF and (data[1] & 0xE0) == 0xE0)):
        return "mp3"
    return None


def validate_audio_upload(
    data: bytes,
    filename: str | None,
    content_type: str | None,
    *,
    size_limit: int | None = None,
) -> dict[str, str]:
    """Validate uploaded audio strictly in memory using magic bytes and safe limits."""
    limit = max_bytes() if size_limit is None else size_limit
    if not data:
        raise DictateValidationError(400, "Audio clip is empty. Nothing was changed.")
    if len(data) > limit:
        raise DictateValidationError(
            413,
            f"Audio clip exceeds the maximum allowed size of {limit / 1_000_000:.1f} MB. Nothing was changed.",
        )

    clean_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if filename:
        safe_name = os.path.basename(filename).strip().lower()
        if "\x00" in safe_name:
            raise DictateValidationError(400, "Invalid audio filename.")
        _, ext = os.path.splitext(safe_name)
        if ext and ext not in ALLOWED_EXTENSIONS:
            raise DictateValidationError(
                415,
                "Unsupported audio file extension. Upload WAV, WebM, OGG, MP4/M4A, MP3, or FLAC.",
            )
    else:
        ext = ""

    if clean_mime and clean_mime != "application/octet-stream":
        if MIME_TO_FORMAT.get(clean_mime) is None:
            raise DictateValidationError(
                415,
                "Unsupported audio MIME type. Upload WAV, WebM, OGG, MP4/M4A, MP3, or FLAC.",
            )

    if len(data) < 2000:
        raise DictateValidationError(400, "Recording too short. Please speak clearly and retry.")

    fmt = _sniff_format(data)
    if fmt is None:
        raise DictateValidationError(
            415,
            "Unsupported or corrupted audio format. Upload WAV, WebM, OGG, MP4/M4A, MP3, or FLAC.",
        )

    if clean_mime and clean_mime != "application/octet-stream":
        declared_fmt = MIME_TO_FORMAT.get(clean_mime)
        if declared_fmt is not None and declared_fmt != fmt:
            raise DictateValidationError(415, "Audio content type does not match the uploaded file data.")

    if ext and EXT_TO_FORMAT.get(ext) != fmt:
        raise DictateValidationError(415, "Audio file extension does not match the uploaded file data.")

    if fmt == "wav":
        problem = wav_problem(data)
        if problem:
            raise DictateValidationError(415, f"Audio {problem}. Nothing was changed.")

    return {
        "format": fmt,
        "canonical_filename": FORMAT_CANONICAL_NAME[fmt],
        "media_type": FORMAT_MIME[fmt],
    }


def _status_code_from_exc(exc: Exception) -> int | None:
    sc = getattr(exc, "status_code", None)
    if isinstance(sc, int):
        return sc
    resp = getattr(exc, "response", None)
    rsc = getattr(resp, "status_code", None)
    return rsc if isinstance(rsc, int) else None


def transcribe_shift_note(
    data: bytes,
    canonical_filename: str,
    media_type: str,
    *,
    language_code: str = "en-IN",
    mode: str = "codemix",
    timeout: float | None = None,
    sarvam_client: Any = None,
) -> dict[str, Any]:
    """Send in-memory audio clip to Sarvam Dictate POST /v2/dictate with domain vocabulary."""
    if not is_enabled():
        raise DictateUnavailable(503, "DISABLED", "Sarvam Dictate is disabled by server configuration.")
    key = os.getenv("SARVAM_API_KEY", "").strip()
    if sarvam_client is None and not key:
        raise DictateUnavailable(503, "NOT_CONFIGURED", "Sarvam Dictate is not configured on this server.")
    if language_code not in SUPPORTED_LANGUAGES:
        raise DictateValidationError(422, "Unsupported dictation language.")
    if mode not in SUPPORTED_MODES:
        raise DictateValidationError(422, "Unsupported dictation mode.")

    req_timeout = timeout_seconds() if timeout is None else max(5.0, min(float(timeout), 45.0))
    client = sarvam_client or SarvamAI(api_subscription_key=key, timeout=req_timeout)

    kwargs: dict[str, Any] = {
        "file": (canonical_filename, data, media_type),
        "mode": mode,
        "style": {"preset": "clean", "rules": STYLE_RULES},
        "vocabulary": build_domain_vocabulary(),
        "context": {
            "text": (
                "Synthetic electrical substation shift-log voice note dictated by an operator. "
                "Advisory documentation only — not an LC approval, switching, or earthing command."
            )
        },
        "request_options": {"timeout_in_seconds": req_timeout, "max_retries": 0},
    }
    if language_code != "auto":
        kwargs["language_code"] = language_code
    pin = pinned_model()
    if pin:
        kwargs["model"] = pin

    try:
        response = client.dictate.transcribe(**kwargs)
    except DictateUnavailable:
        raise
    except TimeoutError as exc:
        raise DictateUnavailable(504, "TIMEOUT", "Dictate timed out. No permit data was changed.") from exc
    except Exception as exc:
        name = type(exc).__name__.lower()
        sc = _status_code_from_exc(exc)
        if "timeout" in name or sc == 408:
            raise DictateUnavailable(504, "TIMEOUT", "Dictate timed out. No permit data was changed.") from exc
        if sc == 402:
            raise DictateUnavailable(503, "QUOTA_EXHAUSTED", "Sarvam Dictate credits are exhausted.") from exc
        if sc == 429:
            raise DictateUnavailable(429, "RATE_LIMITED", "Sarvam Dictate rate limit reached. Wait and retry.") from exc
        if sc in (400, 413, 415):
            raise DictateUnavailable(400, "INVALID_AUDIO", "Dictate could not process this audio clip (must be <= 30 s).") from exc
        raise DictateUnavailable(503, "PROVIDER_ERROR", "Sarvam Dictate is temporarily unavailable. No permit data was changed.") from exc

    raw_transcript = getattr(response, "transcript", None)
    clean_text = getattr(response, "text", None)
    if not isinstance(clean_text, str) and not isinstance(raw_transcript, str):
        raise DictateUnavailable(502, "INVALID_RESPONSE", "Sarvam Dictate returned an unusable response.")

    transcript = (raw_transcript or "").strip() if isinstance(raw_transcript, str) else ""
    text = (clean_text or "").strip() if isinstance(clean_text, str) else transcript
    degraded = getattr(response, "degraded", None)
    if not isinstance(degraded, str):
        degraded = None
    model_used = getattr(response, "model", None)
    model_name = model_used.strip() if isinstance(model_used, str) and model_used.strip() else MODEL_LABEL
    detected_lang = getattr(response, "language_code", None)
    if not isinstance(detected_lang, str) or not detected_lang.strip():
        detected_lang = None if language_code == "auto" else language_code

    corrections_out = []
    raw_corrections = getattr(response, "corrections", None)
    if isinstance(raw_corrections, list):
        for c in raw_corrections[:25]:
            heard = getattr(c, "heard", None) if not isinstance(c, dict) else c.get("heard")
            wrote = getattr(c, "wrote", None) if not isinstance(c, dict) else c.get("wrote")
            source = getattr(c, "source", None) if not isinstance(c, dict) else c.get("source")
            if isinstance(heard, str) and isinstance(wrote, str):
                corrections_out.append({
                    "heard": heard[:120],
                    "wrote": wrote[:120],
                    "source": source if source in ("vocabulary", "reference") else "vocabulary",
                })

    return {
        "model": model_name,
        "endpoint": ENDPOINT,
        "transcript": transcript,
        "text": text,
        "language_code": detected_lang,
        "mode": mode,
        "corrections": corrections_out,
        "degraded": degraded,
        "advisory_only": True,
        "audio_stored": False,
        "note_saved": False,
    }
