"""Body size limit, WAV validation, rate limiting and safe error logging."""
import io
import logging
import os
import time
import wave
from collections import defaultdict, deque

from starlette.responses import JSONResponse

log = logging.getLogger("lckavach")
if os.getenv("LOG_FILE"):
    log.addHandler(logging.FileHandler(os.getenv("LOG_FILE")))


def setting(name, default):
    return int(os.getenv(name, default))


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
    log.error("%s failed [%s] (%s)", stage, category, error_type)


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
    """In-memory sliding window of one minute per client address. Single process only."""

    def __init__(self):
        self.hits = defaultdict(deque)

    def allow(self, key, limit):
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] >= 60:
            q.popleft()
        if len(q) >= limit:
            return False
        q.append(now)
        return True


class Guard:
    """ASGI middleware: rate limit first, then cap the body before anything parses it."""

    def __init__(self, app, limiter):
        self.app, self.limiter = app, limiter

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        ip = (scope.get("client") or ("unknown",))[0]
        path = scope["path"]
        group, env, default = {"/login": ("login", "RATE_LOGIN_PER_MIN", 10),
                               "/voice": ("voice", "RATE_VOICE_PER_MIN", 20),
                               "/api/operator/translate": ("translation", "RATE_TRANSLATE_PER_MIN", 10)}.get(
            path, ("api", "RATE_API_PER_MIN", 240))
        if not self.limiter.allow((ip, group), setting(env, default)):
            response = JSONResponse({"detail": "Too many requests. Wait a minute."}, 429, {"Retry-After": "60"})
            return await response(scope, receive, send)
        if scope["method"] != "POST":
            return await self.app(scope, receive, send)

        limit = setting("MAX_AUDIO_BYTES", 1_000_000) + 10_000 if path == "/voice" else 10_000
        body, more = bytearray(), True
        while more:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body += message.get("body", b"")
            more = message.get("more_body", False)
            if len(body) > limit:
                response = JSONResponse({"detail": "Request is too large. Nothing was changed."}, 413)
                return await response(scope, receive, send)
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()
            sent = True
            return {"type": "http.request", "body": bytes(body), "more_body": False}

        await self.app(scope, replay, send)
