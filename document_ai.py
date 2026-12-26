"""Sarvam Document AI (sarvam-vision-v1) advisory LC permit cross-check.

Compares uploaded synthetic LC permit forms against the active/pending voice permit
using deterministic rules only. Never persists uploaded files, never logs extracted
text, and never changes permit state.
"""
import io
import json
import os
import re
import struct
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sarvamai import SarvamAI

from rules import CREW, FEEDERS

MODEL = "sarvam-vision-v1"
SUPPORTED_LANGUAGES = {
    "en-IN": "English",
    "hi-IN": "Hindi",
    "te-IN": "Telugu",
    "indic": "Auto Indic / mixed",
}
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
ALLOWED_MIME_BY_FORMAT = {
    "pdf": {"application/pdf", "application/octet-stream", ""},
    "png": {"image/png", "application/octet-stream", ""},
    "jpeg": {"image/jpeg", "image/jpg", "application/octet-stream", ""},
}
FORMAT_TO_EXT = {"pdf": ".pdf", "png": ".png", "jpeg": ".jpg"}
FORMAT_TO_MIME = {"pdf": "application/pdf", "png": "image/png", "jpeg": "image/jpeg"}
EXT_TO_FORMAT = {".pdf": "pdf", ".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg"}

REQUIRED_FIELDS = ("feeder", "section")
ADVISORY_FIELDS = ("permit_date", "time_window", "work_description", "crew_names")
ALL_FIELDS = REQUIRED_FIELDS + ADVISORY_FIELDS

_DIGIT_MAP = str.maketrans("०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯", "01234567890123456789")
_WS_RE = re.compile(r"\s+")
_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_PDF_PAGE_RE = re.compile(rb"/Type\s*/Page\b")
_PDF_UNSAFE_RE = re.compile(rb"/(?:JavaScript|JS|Launch|EmbeddedFile|OpenAction)\b")
_PDF_ENCRYPT_RE = re.compile(rb"/Encrypt\b")

EXTRACTION_SCHEMA = json.dumps({
    "type": "object",
    "properties": {
        "feeder": {
            "type": "string",
            "description": "Feeder name or number printed on the LC permit form, e.g. 'Mango', '2', or 'Feeder 2'. Leave null if missing or illegible.",
        },
        "section": {
            "type": "string",
            "description": "Pole or section number printed on the LC permit form, e.g. '5' or 'Pole 5'. Leave null if missing or illegible.",
        },
        "permit_date": {
            "type": "string",
            "description": "Permit date as printed on the form (prefer YYYY-MM-DD if clearly shown). Leave null if missing or illegible.",
        },
        "time_window": {
            "type": "string",
            "description": "Requested outage or work time window printed on the form, e.g. '09:00 - 11:00'. Leave null if missing.",
        },
        "work_description": {
            "type": "string",
            "description": "Brief planned maintenance work description printed on the form. Leave null if missing.",
        },
        "crew_names": {
            "type": "array",
            "items": {"type": "string"},
            "description": "List of crew member names written or printed on the form. Empty array or null if none listed.",
        },
    },
}, separators=(",", ":"))

INSTRUCTIONS = (
    "Extract only values explicitly printed or written on this synthetic Line Clear (LC) permit form. "
    "Do not guess, infer, or auto-fill missing or illegible fields; leave them null. "
    "Copy feeder and pole/section labels accurately. Format permit_date as YYYY-MM-DD only if unambiguous."
)


class DocumentValidationError(Exception):
    """Safe user-facing validation failure with an HTTP status and fixed code."""

    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.status = status


class DocumentAIUnavailable(Exception):
    """Safe provider/response failure with an allowlisted diagnostic code."""

    CODES = {
        "DISABLED",
        "NOT_CONFIGURED",
        "QUOTA_EXHAUSTED",
        "PROVIDER_ERROR",
        "TIMEOUT",
        "JOB_REJECTED",
        "INVALID_RESPONSE",
    }

    def __init__(self, code: str, message: str, status: int = 503):
        super().__init__(message)
        self.code = code if code in self.CODES else "PROVIDER_ERROR"
        self.status = status


def is_enabled() -> bool:
    return os.getenv("LC_DOCUMENT_AI_ENABLED", "off").strip().lower() in {"1", "true", "on", "yes"}


def max_bytes() -> int:
    return max(1024, int(os.getenv("MAX_DOCUMENT_BYTES", "5000000")))


def max_pages() -> int:
    return max(1, min(int(os.getenv("MAX_DOCUMENT_PAGES", "5")), 20))


def min_confidence() -> float:
    try:
        value = float(os.getenv("DOCUMENT_AI_MIN_CONFIDENCE", "0.6"))
    except ValueError:
        return 0.6
    return max(0.0, min(value, 1.0))


def poll_timeout_seconds() -> float:
    try:
        value = float(os.getenv("DOCUMENT_AI_POLL_TIMEOUT_SECONDS", "45"))
    except ValueError:
        return 45.0
    return max(5.0, min(value, 120.0))


def _detect_magic_format(data: bytes) -> str | None:
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    return None


def _validate_pdf(data: bytes, page_limit: int) -> int:
    if not re.match(rb"^%PDF-(?:1\.\d|2\.\d)", data[:16]):
        raise DocumentValidationError("CORRUPT_PDF", "The PDF header is invalid or corrupted.", 415)
    if b"%%EOF" not in data[-2048:]:
        raise DocumentValidationError("CORRUPT_PDF", "The PDF appears truncated or corrupted.", 415)
    if _PDF_ENCRYPT_RE.search(data):
        raise DocumentValidationError(
            "ENCRYPTED_PDF",
            "Password-protected or encrypted PDFs are not supported. Upload an unlocked synthetic PDF.",
            422,
        )
    if _PDF_UNSAFE_RE.search(data):
        raise DocumentValidationError(
            "UNSAFE_PDF",
            "PDF contains active scripts, launch actions, or embedded files and was rejected.",
            415,
        )
    # \b after Page excludes /Type /Pages container dictionaries.
    page_count = len(_PDF_PAGE_RE.findall(data))
    if page_count < 1:
        raise DocumentValidationError("CORRUPT_PDF", "The PDF has no readable page objects.", 422)
    if page_count > page_limit:
        raise DocumentValidationError(
            "TOO_MANY_PAGES",
            f"PDF has {page_count} pages. Maximum allowed is {page_limit} pages.",
            422,
        )
    return page_count


def _validate_png(data: bytes) -> int:
    if len(data) < 33:
        raise DocumentValidationError("CORRUPT_IMAGE", "The PNG image is truncated or invalid.", 415)
    length, chunk_type = struct.unpack(">I4s", data[8:16])
    if length != 13 or chunk_type != b"IHDR":
        raise DocumentValidationError("CORRUPT_IMAGE", "The PNG header is invalid.", 415)
    width, height = struct.unpack(">II", data[16:24])
    if width < 1 or height < 1 or width > 16000 or height > 16000:
        raise DocumentValidationError("CORRUPT_IMAGE", "The PNG dimensions are outside safe limits.", 422)
    if b"IEND" not in data[-16:]:
        raise DocumentValidationError("CORRUPT_IMAGE", "The PNG image appears incomplete or corrupted.", 415)
    return 1


def _validate_jpeg(data: bytes) -> int:
    if len(data) < 20:
        raise DocumentValidationError("CORRUPT_IMAGE", "The JPEG image is truncated or invalid.", 415)
    marker = data[3]
    valid_markers = set(range(0xE0, 0xF0)) | {0xDB, 0xFE, 0xC0, 0xC1, 0xC2, 0xC4}
    if marker not in valid_markers:
        raise DocumentValidationError("CORRUPT_IMAGE", "The JPEG marker header is invalid.", 415)
    trimmed = data.rstrip(b"\x00\r\n")
    if not trimmed.endswith(b"\xff\xd9"):
        raise DocumentValidationError("CORRUPT_IMAGE", "The JPEG image appears incomplete or corrupted.", 415)
    return 1


def validate_upload(data: bytes, filename: str | None, content_type: str | None,
                    size_limit: int | None = None, page_limit: int | None = None) -> dict[str, Any]:
    """Validate actual file bytes, extension, MIME type, size, and basic integrity."""
    size_limit = size_limit if size_limit is not None else max_bytes()
    page_limit = page_limit if page_limit is not None else max_pages()

    if not data:
        raise DocumentValidationError("EMPTY_FILE", "The uploaded file is empty.", 400)
    if len(data) > size_limit:
        mb = size_limit / 1_000_000
        raise DocumentValidationError(
            "FILE_TOO_LARGE",
            f"File exceeds the maximum allowed size of {mb:.1f} MB.",
            413,
        )

    raw_name = (filename or "").strip()
    ext = Path(raw_name).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentValidationError(
            "UNSUPPORTED_TYPE",
            "Only PDF, PNG, and JPEG (.pdf, .png, .jpg, .jpeg) documents are accepted.",
            415,
        )
    # Reject disguised multi-extension executables/scripts (e.g. permit.exe.pdf or permit.pdf.exe).
    parts = [p.lower() for p in Path(raw_name).name.split(".") if p]
    blocked_parts = {"exe", "dll", "bat", "cmd", "ps1", "sh", "js", "vbs", "msi", "php", "py", "html", "htm", "svg"}
    if len(parts) > 2 and any(p in blocked_parts for p in parts[:-1]):
        raise DocumentValidationError("UNSUPPORTED_TYPE", "Ambiguous or unsafe filename rejected.", 415)

    magic = _detect_magic_format(data)
    if magic is None or EXT_TO_FORMAT.get(ext) != magic:
        raise DocumentValidationError(
            "CONTENT_TYPE_MISMATCH",
            "File content does not match a supported PDF, PNG, or JPEG document.",
            415,
        )

    declared_mime = (content_type or "").split(";", 1)[0].strip().lower()
    if declared_mime not in ALLOWED_MIME_BY_FORMAT[magic]:
        raise DocumentValidationError(
            "CONTENT_TYPE_MISMATCH",
            "Uploaded MIME type does not match a supported PDF, PNG, or JPEG document.",
            415,
        )

    if magic == "pdf":
        page_count = _validate_pdf(data, page_limit)
    elif magic == "png":
        page_count = _validate_png(data)
    else:
        page_count = _validate_jpeg(data)

    return {
        "format": magic,
        "canonical_filename": f"permit{FORMAT_TO_EXT[magic]}",
        "media_type": FORMAT_TO_MIME[magic],
        "size_bytes": len(data),
        "estimated_pages": page_count,
    }


def _clean_text(value: Any, limit: int = 200) -> str | None:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return str(value)
    if not isinstance(value, str):
        return None
    cleaned = _WS_RE.sub(" ", _CTRL_RE.sub("", value)).strip()
    return cleaned[:limit] if cleaned else None


def _parse_confidence(annotations: dict[str, Any], field: str) -> float | None:
    entry = annotations.get(field)
    if not isinstance(entry, dict):
        return None
    conf = entry.get("confidence")
    if isinstance(conf, bool) or not isinstance(conf, (int, float)):
        return None
    return max(0.0, min(1.0, float(conf)))


def _parse_extract_results(raw: Any) -> dict[str, Any]:
    """Strictly validate Sarvam Document AI Extract response and ignore unknown extra fields."""
    if isinstance(raw, dict):
        rtype = raw.get("type")
        result = raw.get("result")
        annotations = raw.get("annotations")
        status = raw.get("status")
        usage = raw.get("usage")
    else:
        rtype = getattr(raw, "type", None)
        result = getattr(raw, "result", None)
        annotations = getattr(raw, "annotations", None)
        status = getattr(raw, "status", None)
        usage = getattr(raw, "usage", None)

    if rtype != "extract" or not isinstance(result, dict):
        raise DocumentAIUnavailable(
            "INVALID_RESPONSE",
            "Document AI returned an unexpected response structure. No permit data was changed.",
        )
    if annotations is None:
        annotations = {}
    if not isinstance(annotations, dict):
        raise DocumentAIUnavailable(
            "INVALID_RESPONSE",
            "Document AI returned invalid confidence annotations. No permit data was changed.",
        )

    raw_crew = result.get("crew_names")
    crew_names: list[str] = []
    if isinstance(raw_crew, list):
        for item in raw_crew[:20]:
            cleaned = _clean_text(item, 64)
            if cleaned:
                crew_names.append(cleaned)
    elif isinstance(raw_crew, str):
        for part in re.split(r"[,;/\n]+", raw_crew)[:20]:
            cleaned = _clean_text(part, 64)
            if cleaned:
                crew_names.append(cleaned)

    fields = {
        "feeder": _clean_text(result.get("feeder"), 80),
        "section": _clean_text(result.get("section"), 40),
        "permit_date": _clean_text(result.get("permit_date"), 40),
        "time_window": _clean_text(result.get("time_window"), 80),
        "work_description": _clean_text(result.get("work_description"), 240),
        "crew_names": crew_names,
    }
    confidences = {field: _parse_confidence(annotations, field) for field in ALL_FIELDS}

    pages_total = None
    if isinstance(usage, dict):
        pages_total = usage.get("pages_total")
    elif usage is not None:
        pages_total = getattr(usage, "pages_total", None)
    if isinstance(pages_total, bool) or not isinstance(pages_total, int):
        pages_total = None

    return {
        "fields": fields,
        "confidences": confidences,
        "pages_total": pages_total,
        "job_status": status if isinstance(status, str) else "completed",
        "model": MODEL,
    }


def extract_document(data: bytes, canonical_filename: str, media_type: str,
                     language: str = "en-IN", *, client: Any = None,
                     timeout: float = 15.0, poll_timeout: float | None = None,
                     poll_interval: float = 1.5) -> dict[str, Any]:
    """Submit a validated document to Sarvam Document AI (Extract) and poll until done."""
    if not is_enabled():
        raise DocumentAIUnavailable(
            "DISABLED",
            "Document AI cross-check is disabled by server configuration.",
            503,
        )
    if client is None:
        key = os.getenv("SARVAM_API_KEY")
        if not key:
            raise DocumentAIUnavailable(
                "NOT_CONFIGURED",
                "Document AI service is not configured.",
                503,
            )
        client = SarvamAI(api_subscription_key=key, timeout=timeout)

    poll_budget = poll_timeout if poll_timeout is not None else poll_timeout_seconds()
    req_opts = {"timeout_in_seconds": timeout, "max_retries": 0}
    try:
        start = client.doc_ai.extract(
            file=[(canonical_filename, io.BytesIO(data), media_type)],
            schema=EXTRACTION_SCHEMA,
            language=language,
            output_format="json",
            mode="basic",
            instructions=INSTRUCTIONS,
            auto_orient=True,
            request_options=req_opts,
        )
        job_id = start.get("job_id") if isinstance(start, dict) else getattr(start, "job_id", None)
        if not isinstance(job_id, str) or not job_id.strip():
            raise DocumentAIUnavailable(
                "INVALID_RESPONSE",
                "Document AI did not return a valid job identifier.",
            )

        deadline = time.monotonic() + poll_budget
        status_value = None
        for _ in range(40):
            status_res = client.doc_ai.get_status(job_id=job_id, request_options=req_opts)
            status_value = status_res.get("status") if isinstance(status_res, dict) else getattr(status_res, "status", None)
            if status_value in {"completed", "partially_completed"}:
                break
            if status_value in {"failed", "rejected"}:
                raise DocumentAIUnavailable(
                    "JOB_REJECTED",
                    "Document AI could not read this document. Try a clearer synthetic PDF or image.",
                    502,
                )
            if time.monotonic() >= deadline:
                raise DocumentAIUnavailable(
                    "TIMEOUT",
                    "Document AI timed out before finishing. No permit data was changed.",
                    504,
                )
            time.sleep(max(0.0, min(poll_interval, max(0.0, deadline - time.monotonic()))))
        else:
            raise DocumentAIUnavailable(
                "TIMEOUT",
                "Document AI timed out before finishing. No permit data was changed.",
                504,
            )

        raw_results = client.doc_ai.get_results(job_id=job_id, format="json", request_options=req_opts)
        return _parse_extract_results(raw_results)
    except DocumentAIUnavailable:
        raise
    except Exception as exc:
        status_code = getattr(exc, "status_code", None)
        if status_code == 402 or type(exc).__name__ == "PaymentRequiredError":
            raise DocumentAIUnavailable(
                "QUOTA_EXHAUSTED",
                "Document AI credits are exhausted. No permit data was changed.",
                503,
            ) from exc
        if isinstance(exc, TimeoutError):
            raise DocumentAIUnavailable(
                "TIMEOUT",
                "Document AI timed out. No permit data was changed.",
                504,
            ) from exc
        raise DocumentAIUnavailable(
            "PROVIDER_ERROR",
            "Document AI is temporarily unavailable. No permit data was changed.",
            502,
        ) from exc


# --- Deterministic Normalization & Comparison ---

def normalize_feeder(raw: str | None) -> tuple[int | None, str]:
    """Normalize safe label prefixes/digits and resolve strictly against rules.FEEDERS.

    Returns (feeder_id, status_reason) where status_reason is 'ok', 'missing', 'ambiguous', or 'unknown'.
    """
    if not raw:
        return None, "missing"
    text = _WS_RE.sub(" ", raw.translate(_DIGIT_MAP).lower()).strip()
    text = re.sub(r"^(?:feeder|fdr|ఫీడర్|फीडर)(?:\s*(?:number|no|నంబర్|नंबर))?[\s#:\-.]*", "", text).strip()
    text = re.sub(r"[\s#:\-.]*(?:feeder|fdr|ఫీడర్|फीडर)$", "", text).strip()
    if not text:
        return None, "missing"
    matches = set()
    for fid, aliases in FEEDERS.items():
        candidates = {str(fid), *(a.lower() for a in aliases)}
        if text in candidates:
            matches.add(fid)
            continue
        tokens = set(re.split(r"[\s,;/()\-]+", text))
        if tokens & candidates:
            matches.add(fid)
    if len(matches) == 1:
        return next(iter(matches)), "ok"
    if len(matches) > 1:
        return None, "ambiguous"
    return None, "unknown"


def normalize_section(raw: str | None) -> tuple[int | None, str]:
    """Normalize pole/section label prefixes and require one strict integer."""
    if not raw:
        return None, "missing"
    text = _WS_RE.sub(" ", raw.translate(_DIGIT_MAP).lower()).strip()
    text = re.sub(r"^(?:pole|section|sec|loc|location|పోల్|సెక్షన్|पोल|सेक्शन)(?:\s*(?:number|no|నంబర్|नंबर))?[\s#:\-.]*", "", text).strip()
    if not text:
        return None, "missing"
    if re.fullmatch(r"\d+", text):
        return int(text), "ok"
    digits = re.findall(r"\d+", text)
    if len(digits) > 1:
        return None, "ambiguous"
    return None, "unknown"


def normalize_date(raw: str | None) -> str | None:
    """Parse unambiguous YYYY-MM-DD or DD-MM-YYYY / DD/MM/YYYY dates into ISO YYYY-MM-DD."""
    if not raw:
        return None
    text = _WS_RE.sub(" ", raw.translate(_DIGIT_MAP)).strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return date.fromisoformat(text).isoformat()
        m = re.fullmatch(r"(\d{2})[/\-](\d{2})[/\-](\d{4})", text)
        if m:
            day, month, year = int(m.group(1)), int(m.group(2)), int(m.group(3))
            return date(year, month, day).isoformat()
    except ValueError:
        return None
    return None


def _normalize_crew_names(raw_names: list[str]) -> tuple[set[str], list[str]]:
    known: set[str] = set()
    unlisted: list[str] = []
    for raw in raw_names:
        norm = _WS_RE.sub(" ", raw.lower()).strip()
        if not norm:
            continue
        matched = None
        for canonical, aliases in CREW.items():
            if norm == canonical.lower() or norm in {a.lower() for a in aliases}:
                matched = canonical
                break
        if matched:
            known.add(matched)
        else:
            unlisted.append(raw)
    return known, unlisted


def compare_with_permit(extracted: dict[str, Any], permit: dict[str, Any] | None,
                        assigned_crew: list[str], *, threshold: float | None = None) -> dict[str, Any]:
    """Deterministically compare extracted document fields against the active/pending permit.

    Required for MATCH: feeder, section (exact match, unambiguous, confidence >= threshold).
    Advisory (reported clearly, never silently ignored): permit_date, time_window, work_description, crew_names.
    """
    threshold = threshold if threshold is not None else min_confidence()
    fields = extracted["fields"]
    confs = extracted["confidences"]
    checks: list[dict[str, Any]] = []
    reasons: list[str] = []
    blocked = False

    if permit is None:
        blocked = True
        reasons.append("No active or pending voice permit exists to compare against.")

    # 1. Required: feeder
    f_conf = confs.get("feeder")
    f_id, f_reason = normalize_feeder(fields.get("feeder"))
    expected_feeder = f"{permit['feeder_name'].title()} (Feeder #{permit['feeder_id']})" if permit else "—"
    if f_reason == "missing":
        f_status, f_note = "MISSING", "Feeder field was not found on the document."
        blocked = True
        reasons.append("Required field 'feeder' is missing from the document.")
    elif f_conf is not None and f_conf < threshold:
        f_status, f_note = "LOW_CONFIDENCE", f"Extracted feeder confidence ({f_conf:.0%}) is below threshold ({threshold:.0%})."
        blocked = True
        reasons.append("Required field 'feeder' has low OCR confidence.")
    elif f_reason == "ambiguous":
        f_status, f_note = "MISMATCH", "Multiple conflicting feeder values were extracted."
        blocked = True
        reasons.append("Required field 'feeder' is ambiguous.")
    elif f_reason == "unknown":
        f_status, f_note = "MISMATCH", "Extracted feeder does not match any known synthetic feeder."
        blocked = True
        reasons.append("Required field 'feeder' does not match a known feeder.")
    elif permit is None:
        f_status, f_note = "MISSING", "No active permit to compare against."
    elif f_id == int(permit["feeder_id"]):
        f_status, f_note = "MATCH", "Matches recorded voice permit feeder."
    else:
        f_status = "MISMATCH"
        matched_name = FEEDERS[f_id][0].title()
        f_note = f"Document says {matched_name} (Feeder #{f_id}), permit records {expected_feeder}."
        blocked = True
        reasons.append("Required field 'feeder' does not match the recorded permit.")
    checks.append({
        "field": "feeder",
        "label": "Feeder",
        "required": True,
        "extracted": fields.get("feeder") or "—",
        "recorded": expected_feeder,
        "confidence": f_conf,
        "status": f_status,
        "note": f_note,
    })

    # 2. Required: section / pole
    s_conf = confs.get("section")
    s_num, s_reason = normalize_section(fields.get("section"))
    expected_section = str(permit["section"]) if permit else "—"
    if s_reason == "missing":
        s_status, s_note = "MISSING", "Pole/section field was not found on the document."
        blocked = True
        reasons.append("Required field 'section' is missing from the document.")
    elif s_conf is not None and s_conf < threshold:
        s_status, s_note = "LOW_CONFIDENCE", f"Extracted pole/section confidence ({s_conf:.0%}) is below threshold ({threshold:.0%})."
        blocked = True
        reasons.append("Required field 'section' has low OCR confidence.")
    elif s_reason == "ambiguous":
        s_status, s_note = "MISMATCH", "Multiple conflicting pole/section numbers were extracted."
        blocked = True
        reasons.append("Required field 'section' is ambiguous.")
    elif s_reason == "unknown":
        s_status, s_note = "MISMATCH", "Extracted pole/section could not be parsed as a single pole number."
        blocked = True
        reasons.append("Required field 'section' is invalid or illegible.")
    elif permit is None:
        s_status, s_note = "MISSING", "No active permit to compare against."
    elif s_num == int(permit["section"]):
        s_status, s_note = "MATCH", "Matches recorded voice permit pole/section."
    else:
        s_status = "MISMATCH"
        s_note = f"Document says Pole {s_num}, permit records Pole {expected_section}."
        blocked = True
        reasons.append("Required field 'section' does not match the recorded permit.")
    checks.append({
        "field": "section",
        "label": "Pole / Section",
        "required": True,
        "extracted": fields.get("section") or "—",
        "recorded": expected_section,
        "confidence": s_conf,
        "status": s_status,
        "note": s_note,
    })

    # 3. Advisory: permit_date
    d_conf = confs.get("permit_date")
    d_iso = normalize_date(fields.get("permit_date"))
    rec_date = None
    if permit and permit.get("created_at"):
        try:
            rec_date = datetime.fromisoformat(str(permit["created_at"])).date().isoformat()
        except ValueError:
            rec_date = str(permit["created_at"])[:10]
    if not fields.get("permit_date"):
        d_status, d_note = "MISSING", "Advisory: permit date was not found on the document."
    elif d_conf is not None and d_conf < threshold:
        d_status, d_note = "LOW_CONFIDENCE", f"Advisory: date confidence ({d_conf:.0%}) is below threshold."
    elif d_iso is None:
        d_status, d_note = "MISMATCH", "Advisory: date format could not be parsed unambiguously."
    elif rec_date is None:
        d_status, d_note = "MISSING", "No active permit date to compare against."
    elif d_iso == rec_date:
        d_status, d_note = "MATCH", "Matches recorded permit creation date (UTC)."
    else:
        d_status, d_note = "MISMATCH", f"Advisory: document date {d_iso} differs from permit UTC date {rec_date}."
    checks.append({
        "field": "permit_date",
        "label": "Permit Date",
        "required": False,
        "extracted": fields.get("permit_date") or "—",
        "recorded": rec_date or "—",
        "confidence": d_conf,
        "status": d_status,
        "note": d_note,
    })

    # 4. Advisory: crew_names
    c_conf = confs.get("crew_names")
    doc_crew_raw = fields.get("crew_names") or []
    rec_crew_set = set(assigned_crew)
    if not doc_crew_raw:
        c_status, c_note = "MISSING", "Advisory: no crew names listed on the document."
    elif c_conf is not None and c_conf < threshold:
        c_status, c_note = "LOW_CONFIDENCE", f"Advisory: crew list confidence ({c_conf:.0%}) is below threshold."
    else:
        doc_crew, unlisted = _normalize_crew_names(doc_crew_raw)
        if unlisted:
            c_status, c_note = "MISMATCH", "Advisory: document includes unlisted crew name(s)."
        elif not permit:
            c_status, c_note = "MISSING", "No active permit roster to compare against."
        elif doc_crew == rec_crew_set:
            c_status, c_note = "MATCH", "Matches assigned permit crew roster."
        else:
            missing_crew = sorted(rec_crew_set - doc_crew)
            extra_crew = sorted(doc_crew - rec_crew_set)
            parts = []
            if missing_crew:
                parts.append(f"missing {', '.join(missing_crew)}")
            if extra_crew:
                parts.append(f"unexpected {', '.join(extra_crew)}")
            c_status, c_note = "MISMATCH", f"Advisory: crew differs from assigned roster ({'; '.join(parts)})."
    checks.append({
        "field": "crew_names",
        "label": "Crew Names",
        "required": False,
        "extracted": ", ".join(doc_crew_raw) if doc_crew_raw else "—",
        "recorded": ", ".join(sorted(rec_crew_set)) if rec_crew_set else "—",
        "confidence": c_conf,
        "status": c_status,
        "note": c_note,
    })

    # 5. Advisory: time_window (not captured in voice workflow)
    tw = fields.get("time_window")
    checks.append({
        "field": "time_window",
        "label": "Time Window",
        "required": False,
        "extracted": tw or "—",
        "recorded": "Not captured by voice",
        "confidence": confs.get("time_window"),
        "status": "ADVISORY" if tw else "MISSING",
        "note": "Advisory: display-only field from document." if tw else "Not listed on the document.",
    })

    # 6. Advisory: work_description (not captured in voice workflow)
    wd = fields.get("work_description")
    checks.append({
        "field": "work_description",
        "label": "Work Description",
        "required": False,
        "extracted": wd or "—",
        "recorded": "Not captured by voice",
        "confidence": confs.get("work_description"),
        "status": "ADVISORY" if wd else "MISSING",
        "note": "Advisory: display-only field from document." if wd else "Not listed on the document.",
    })

    verdict = "BLOCKED" if blocked else "MATCH"
    matched_fields = [c["field"] for c in checks if c["status"] == "MATCH"]
    mismatched_fields = [c["field"] for c in checks if c["status"] in {"MISMATCH", "LOW_CONFIDENCE"}]
    missing_fields = [c["field"] for c in checks if c["status"] == "MISSING"]

    return {
        "verdict": verdict,
        "reasons": reasons,
        "field_checks": checks,
        "matched_fields": matched_fields,
        "mismatched_fields": mismatched_fields,
        "missing_fields": missing_fields,
    }


def build_synthetic_sample_pdf(kind: str, permit: dict[str, Any] | None = None,
                               assigned_crew: list[str] | None = None) -> bytes:
    """Generate a clearly watermarked synthetic LC permit form PDF for hackathon demo testing."""
    from html import escape
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    base_feeder_id = int(permit["feeder_id"]) if permit else 2
    base_feeder_name = str(permit["feeder_name"]).title() if permit else "Mango"
    base_section = int(permit["section"]) if permit else 5
    base_date = str(permit["created_at"])[:10] if (permit and permit.get("created_at")) else date.today().isoformat()
    base_crew = sorted(assigned_crew) if assigned_crew else ["Mahesh", "Ramesh", "Suresh"]

    if kind == "mismatch":
        other_id = next(fid for fid in sorted(FEEDERS) if fid != base_feeder_id)
        feeder_label = f"{FEEDERS[other_id][0].title()} (Feeder {other_id})"
        section_label = f"Pole {base_section + 4}"
        title_suffix = "MISMATCHED VARIANT"
        crew_label = ", ".join(base_crew[:1]) if base_crew else "Ramesh"
    else:
        feeder_label = f"{base_feeder_name} (Feeder {base_feeder_id})"
        section_label = f"Pole {base_section}"
        title_suffix = "MATCHING SAMPLE"
        crew_label = ", ".join(base_crew)

    out = io.BytesIO()
    doc = SimpleDocTemplate(
        out, pagesize=A4, rightMargin=18 * mm, leftMargin=18 * mm,
        topMargin=18 * mm, bottomMargin=18 * mm,
        title=f"LC Kavach Synthetic Permit ({title_suffix})",
    )
    styles = getSampleStyleSheet()
    rows = [
        ["Document Type", "Synthetic Line Clear (LC) Permit Request Form"],
        ["Feeder", feeder_label],
        ["Pole / Section", section_label],
        ["Permit Date", base_date],
        ["Time Window", "09:00 - 11:00"],
        ["Work Description", "Routine insulator inspection (synthetic demo only)"],
        ["Crew Names", crew_label],
    ]
    data = [[Paragraph(f"<b>{escape(k)}</b>", styles["BodyText"]),
             Paragraph(escape(v), styles["BodyText"])] for k, v in rows]
    table = Table(data, colWidths=[52 * mm, 120 * mm], hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#eef4fb")),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#b8c8da")),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
    ]))
    story = [
        Paragraph("<b>SYNTHETIC DEMO — NOT A REAL PERMIT</b>", styles["Heading2"]),
        Paragraph(
            f"LC Kavach Hackathon Sample ({escape(title_suffix)}) · Invented data only",
            styles["Normal"],
        ),
        Spacer(1, 8 * mm),
        table,
        Spacer(1, 8 * mm),
        Paragraph(
            "Safety Notice: This synthetic form is for testing the advisory Sarvam Document AI "
            "cross-check only. It does not authorize switching, isolation, earthing, or energization, "
            "and is not proof of electrical safety.",
            styles["Italic"],
        ),
    ]
    doc.build(story)
    return out.getvalue()
