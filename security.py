"""Body size limit, WAV validation, rate limiting and safe error logging."""
import io
import logging
import os
import time
import wave
from collections import defaultdict, deque
from urllib.parse import urlparse

from starlette.responses import JSONResponse

log = logging.getLogger("lckavach")
if os.getenv("LOG_FILE"):
    log.addHandler(logging.FileHandler(os.getenv("LOG_FILE")))


def setting(name, default):
    return int(os.getenv(name, default))


def is_https_request(scope, headers):
    """Detect HTTPS either directly or behind a trusted TLS-terminating proxy."""
    if os.getenv("LC_COOKIE_SECURE", "").strip().lower() in {"1", "true", "on", "yes"}:
        return True
    if scope.get("scheme") == "https":
        return True
    proto = headers.get("x-forwarded-proto", "").split(",", 1)[0].strip().lower()
    return proto == "https"


def is_same_origin(headers):
    """Reject cross-site browser requests when Fetch Metadata or Origin is present."""
    fetch_site = headers.get("sec-fetch-site", "").strip().lower()
    if fetch_site == "cross-site":
        return False
    origin = headers.get("origin", "").strip()
    if not origin:
        return True
    if origin.lower() == "null":
        return False
    host = headers.get("host", "").strip().lower()
    if not host:
        return False
    parsed = urlparse(origin)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return False
    return parsed.netloc.lower() == host


def security_headers(https=False, cache_control=None):
    """Security headers compatible with embedded HTML UI, voice audio, and local HTTP dev."""
    headers = {
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "no-referrer",
        "Permissions-Policy": "camera=(), geolocation=(), payment=(), usb=(), microphone=(self)",
        "Cross-Origin-Opener-Policy": "same-origin",
        "Content-Security-Policy": (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "media-src 'self' data: blob:; "
            "connect-src 'self'; "
            "object-src 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'"
        ),
    }
    if cache_control:
        headers["Cache-Control"] = cache_control
    if https:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return headers


def _cache_policy(path):
    if path in {"/", "/operator", "/auth.js", "/vad.js"}:
        return "no-cache"
    return "no-store"


def _rate_bucket(path):
    if path == "/login":
        return ("login", "RATE_LOGIN_PER_MIN", 10)
    if path == "/voice":
        return ("voice", "RATE_VOICE_PER_MIN", 20)
    if path == "/api/operator/translate":
        return ("translation", "RATE_TRANSLATE_PER_MIN", 10)
    if path == "/api/operator/document-check":
        return ("document_ai", "RATE_DOCUMENT_PER_MIN", 10)
    if path == "/api/operator/dictate":
        return ("dictate", "RATE_DICTATE_PER_MIN", 10)
    if path in {
        "/api/operator/reports/permits.csv",
        "/api/operator/reports/audit.csv",
        "/api/operator/reports/permits.pdf",
        "/api/operator/reports/audit.pdf",
    }:
        return ("reports", "RATE_REPORTS_PER_MIN", 30)
    if path.startswith("/decide/"):
        return ("decide", "RATE_DECIDE_PER_MIN", 30)
    if path == "/clear":
        return ("clear", "RATE_CLEAR_PER_MIN", 30)
    return ("api", "RATE_API_PER_MIN", 240)


def log_provider_error(stage, error):
    text = f"{type(error).__name__}: {error}"
    cause = error.__cause__
    if cause:
        text += f" | {type(cause).__name__}: {cause}"
    key = os.getenv("SARVAM_API_KEY")
    if key:
        text = text.replace(key, "[REDACTED]")
    log.error("%s failed: %s", stage, text[:2000])

def log_operator_summary_error(stage, error):
    """Log only allowlisted diagnostic metadata; never log exception messages."""
    categories = {
        "PROVIDER_ERROR",
        "INCOMPLETE_RESPONSE",
        "SCHEMA_ERROR",
        "GROUNDING_REJECTION",
        "UNKNOWN_ERROR",
    }
    category = getattr(error, "category", "UNKNOWN_ERROR")
    if not isinstance(category, str) or category not in categories:
        category = "UNKNOWN_ERROR"

    cause = error.__cause__
    error_type = type(cause).__name__ if cause is not None else type(error).__name__
    diagnostic = getattr(error, "diagnostic_code", None)
    if category == "GROUNDING_REJECTION" and isinstance(diagnostic, str):
        allowed = {
            "SNAPSHOT_JSON_INVALID", "SNAPSHOT_STRUCTURE_INVALID",
            "UNSUPPORTED_DATE", "INCONSISTENCY_TERM", "RETURN_CONFIRMATION_STATE",
            "RETURN_CONFIRMATION_COUNT", "RETURN_CONFIRMATION_WORDING",
            "REVIEW_FLAG_UNGROUNDED", "MISMATCH_NOT_SURFACED",
            "DUPLICATE_REVIEW_FINDING", "EMPTY_PERMIT_COUNT",
            "EMPTY_AUDIT_COUNT", "SAFETY_DISCLAIMER_MISSING", "GROUNDING_OTHER",
        }
        if diagnostic in allowed:
            log.error("%s failed [%s:%s] (%s)", stage, category, diagnostic, error_type)
            return
    log.error("%s failed [%s] (%s)", stage, category, error_type)


def log_document_ai_error(stage, error):
    """Log only allowlisted Document AI error code and exception type; never log document text."""
    allowed = {
        "DISABLED", "NOT_CONFIGURED", "QUOTA_EXHAUSTED",
        "PROVIDER_ERROR", "TIMEOUT", "JOB_REJECTED", "INVALID_RESPONSE",
    }
    code = getattr(error, "code", "PROVIDER_ERROR")
    if not isinstance(code, str) or code not in allowed:
        code = "PROVIDER_ERROR"
    cause = error.__cause__
    error_type = type(cause).__name__ if cause is not None else type(error).__name__
    log.error("%s failed [%s] (%s)", stage, code, error_type)


def log_dictate_error(stage, error):
    """Log only allowlisted Dictate error code and exception type; never log audio or text."""
    allowed = {
        "DISABLED", "NOT_CONFIGURED", "QUOTA_EXHAUSTED",
        "RATE_LIMITED", "INVALID_AUDIO", "PROVIDER_ERROR",
        "TIMEOUT", "INVALID_RESPONSE",
    }
    code = getattr(error, "code", "PROVIDER_ERROR")
    if not isinstance(code, str) or code not in allowed:
        code = "PROVIDER_ERROR"
    cause = error.__cause__
    error_type = type(cause).__name__ if cause is not None else type(error).__name__
    log.error("%s failed [%s] (%s)", stage, code, error_type)


def wav_problem(data):
    """Return why the bytes are not an acceptable recording, or None."""
    try:
        with wave.open(io.BytesIO(data)) as w:
            channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            body = w.readframes(frames)
    except Exception:
        return "not a valid PCM WAV file"
    if channels != 1 or width != 2 or not 8000 <= rate <= 48000:
        return "must be 16-bit mono WAV, 8 to 48 kHz"
    if len(body) != frames * 2 or not 0.05 <= frames / rate <= 30:
        return "is truncated or not between 0.05 and 30 seconds"
    return None


class RateLimiter:
    """In-memory sliding window of one minute per key with stale-key pruning."""

    def __init__(self, max_keys=10_000):
        self.hits = defaultdict(deque)
        self._max_keys = max_keys
        self._calls = 0

    def _prune(self, now):
        stale = [key for key, q in self.hits.items() if not q or now - q[-1] >= 60]
        for key in stale:
            self.hits.pop(key, None)
        if len(self.hits) > self._max_keys:
            overflow = len(self.hits) - self._max_keys
            for key in list(self.hits.keys())[:overflow]:
                self.hits.pop(key, None)

    def allow(self, key, limit):
        now = time.monotonic()
        self._calls += 1
        if key not in self.hits and len(self.hits) >= self._max_keys:
            self._prune(now)
            if len(self.hits) >= self._max_keys:
                overflow = len(self.hits) - self._max_keys + 1
                for old_key in list(self.hits.keys())[:overflow]:
                    self.hits.pop(old_key, None)
        elif self._calls % 200 == 0:
            self._prune(now)
        q = self.hits[key]
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


class Guard:
    """ASGI middleware: security headers, origin check, rate limits, and body size cap."""

    def __init__(self, app, limiter):
        self.app, self.limiter = app, limiter

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        raw_headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
        path = scope["path"]
        method = scope["method"].upper()
        https = is_https_request(scope, raw_headers)
        sec_headers = security_headers(https=https, cache_control=_cache_policy(path))

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = list(message.get("headers", []))
                existing = {k.lower() for k, _ in headers}
                for key, value in sec_headers.items():
                    if key.lower().encode("latin-1") not in existing:
                        headers.append((key.lower().encode("latin-1"), value.encode("latin-1")))
                message = {**message, "headers": headers}
            await send(message)

        if method in {"POST", "PUT", "PATCH", "DELETE"} and not is_same_origin(raw_headers):
            response = JSONResponse({"detail": "Cross-site request blocked."}, 403)
            return await response(scope, receive, send_with_headers)

        ip = (scope.get("client") or ("unknown",))[0]
        group, env, default = _rate_bucket(path)
        if not self.limiter.allow((ip, group), setting(env, default)):
            response = JSONResponse({"detail": "Too many requests. Wait a minute."}, 429, {"Retry-After": "60"})
            return await response(scope, receive, send_with_headers)
        if method not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send_with_headers)

        if path == "/voice":
            limit = setting("MAX_AUDIO_BYTES", 1_000_000) + 10_000
        elif path == "/api/operator/document-check":
            limit = setting("MAX_DOCUMENT_BYTES", 5_000_000) + 64_000
        elif path == "/api/operator/dictate":
            limit = setting("MAX_DICTATE_BYTES", 2_000_000) + 64_000
        else:
            limit = 10_000
        declared = raw_headers.get("content-length")
        if declared:
            try:
                if int(declared) > limit:
                    response = JSONResponse({"detail": "Request is too large. Nothing was changed."}, 413)
                    return await response(scope, receive, send_with_headers)
            except ValueError:
                response = JSONResponse({"detail": "Invalid Content-Length header."}, 400)
                return await response(scope, receive, send_with_headers)

        body, more = bytearray(), True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > limit:
                response = JSONResponse({"detail": "Request is too large. Nothing was changed."}, 413)
                return await response(scope, receive, send_with_headers)
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send_with_headers)
