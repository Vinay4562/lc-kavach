"""LC Kavach: voice request and read-back check."""
import hmac
import json
import logging
import os
import secrets
import sqlite3
from dotenv import load_dotenv
from fastapi import Body, Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field
from sarvamai import SarvamAI
import extraction
from auth import AuthError, AuthStore
from security import Guard, RateLimiter, is_https_request, log_operator_summary_error, log_provider_error, setting, wav_problem

SESSION_COOKIE = "lc_session"
CSRF_COOKIE = "lc_csrf"
CSRF_HEADER = "x-csrf-token"
log = logging.getLogger("lckavach")

load_dotenv()
TTS_MODEL = os.getenv("TTS_MODEL", "bulbul:v4-flash")
TTS_SPEAKER = os.getenv("TTS_SPEAKER", "kavitha_te_conversation")
TTS_HI_SPEAKER = os.getenv("TTS_HI_SPEAKER", "aparna_hi_customer")
app = FastAPI(title="LC Kavach", docs_url=None, redoc_url=None, openapi_url=None)
limiter = RateLimiter()
app.add_middleware(Guard, limiter=limiter)
SPEECH_DOWN = "Speech service is unavailable. Nothing was changed. Follow the manual procedure."
store = AuthStore(os.getenv("LC_DB", "lc_kavach.db"))


@app.exception_handler(sqlite3.Error)
def database_error(request, exc):
    log.error("database error (%s)", type(exc).__name__)
    return JSONResponse({"detail": "Database error. Nothing was changed. Follow the manual procedure."}, 503)


@app.exception_handler(AuthError)
def auth_error(request, exc):
    return JSONResponse({"detail": exc.detail}, exc.status)


@app.exception_handler(Exception)
def unexpected_error(request, exc):
    log.error("unhandled error (%s)", type(exc).__name__)
    return JSONResponse({"detail": "Internal error. Nothing was changed. Follow the manual procedure."}, 500)


def _request_https(request: Request) -> bool:
    return is_https_request(request.scope, {k.lower(): v for k, v in request.headers.items()})


def resolve_auth(request: Request) -> tuple[str, str]:
    """Return (token, source) where source is 'bearer', 'cookie', or 'none'."""
    auth_header = request.headers.get("authorization")
    if auth_header is not None:
        parts = auth_header.strip().split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "bearer" and parts[1].strip():
            return parts[1].strip(), "bearer"
        return "", "invalid"
    cookie_token = request.cookies.get(SESSION_COOKIE, "").strip()
    if cookie_token:
        return cookie_token, "cookie"
    return "", "none"


def _verify_csrf(request: Request) -> None:
    cookie_csrf = request.cookies.get(CSRF_COOKIE, "")
    header_csrf = request.headers.get(CSRF_HEADER, "")
    if not cookie_csrf or not header_csrf or not hmac.compare_digest(cookie_csrf, header_csrf):
        raise HTTPException(403, "Invalid or missing CSRF token.")


def require(*roles):
    def check(request: Request):
        token, source = resolve_auth(request)
        if source == "cookie" and request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
            _verify_csrf(request)
        store.user(token, roles)
        return token
    return check


@app.post("/login")
def login(request: Request, response: Response,
          name: str = Body(min_length=1, max_length=64),
          pin: str = Body(min_length=1, max_length=32)):
    prior_cookie = request.cookies.get(SESSION_COOKIE, "")
    result = store.login(name, pin, rotate_token=prior_cookie or None)
    csrf_token = secrets.token_urlsafe(24)
    secure = _request_https(request)
    response.set_cookie(
        SESSION_COOKIE, result["token"],
        max_age=result["expires_in"], path="/",
        httponly=True, samesite="strict", secure=secure,
    )
    response.set_cookie(
        CSRF_COOKIE, csrf_token,
        max_age=result["expires_in"], path="/",
        httponly=False, samesite="strict", secure=secure,
    )
    return {**result, "csrf_token": csrf_token}


@app.get("/api/session")
def session_state(request: Request, response: Response,
                  token: str = Depends(require("lineman", "operator", "crew"))):
    info = store.session_info(token)
    csrf_token = request.cookies.get(CSRF_COOKIE, "")
    if not csrf_token:
        csrf_token = secrets.token_urlsafe(24)
        response.set_cookie(
            CSRF_COOKIE, csrf_token,
            max_age=max(1, info["expires_in"]), path="/",
            httponly=False, samesite="strict", secure=_request_https(request),
        )
    return {**info, "csrf_token": csrf_token}


@app.post("/logout")
def logout(request: Request, response: Response):
    token, source = resolve_auth(request)
    if source == "cookie":
        _verify_csrf(request)
    secure = _request_https(request)
    try:
        store.logout(token)
    finally:
        response.delete_cookie(SESSION_COOKIE, path="/", samesite="strict", secure=secure)
        response.delete_cookie(CSRF_COOKIE, path="/", samesite="strict", secure=secure)
    return {"ok": True}


@app.get("/auth.js")
def auth_js():
    return FileResponse("static/auth.js")


def client() -> SarvamAI:
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        log_provider_error("configuration", RuntimeError("SARVAM_API_KEY is missing"))
        raise HTTPException(503, SPEECH_DOWN)
    return SarvamAI(api_subscription_key=key, timeout=setting("SARVAM_TIMEOUT_SECONDS", 15))


@app.get("/")
def home():
    return FileResponse("static/index.html")


def request_gate(sarvam, token, heard):
    """Call 105B before the database transaction, only when a lineman may be starting a request."""
    if os.getenv("EXTRACTION", "on") == "off":
        return None
    role = store.user(token, ("lineman", "crew"))[2]
    if role != "lineman" or store.status()["state"] not in ("IDLE", "RETURNED"):
        result = ("extraction_not_run", None)  # fail closed if the state changes meanwhile
    else:
        try:
            found = extraction.extract(sarvam, heard)
            reason = extraction.check(found, heard)
            result = (f"extraction_blocked:{reason}" if reason else None, found.model_dump_json())
        except extraction.ExtractionError as e:
            log_provider_error("extraction", e)
            result = (f"extraction_blocked:{e.reason}", None)
    return lambda: (result[0], result[1])


@app.post("/voice")
def voice(audio: UploadFile = File(...), language_code: str = Form("te-IN"),
          token: str = Depends(require("lineman", "crew"))):
    if language_code not in {"te-IN", "hi-IN"}:
        raise HTTPException(422, "Choose Telugu or Hindi voice input.")
    max_audio = setting("MAX_AUDIO_BYTES", 1_000_000)
    data = audio.file.read(max_audio + 1)
    if len(data) > max_audio:
        store.note_as(token, "audio_too_large")
        raise HTTPException(413, "Recording is too large. Nothing was changed.")
    if len(data) < 2000:
        store.note_as(token, "recording_too_short")
        raise HTTPException(400, "Recording too short. Please speak again.")
    problem = "content type must be audio/wav" if audio.content_type not in (
        "audio/wav", "audio/x-wav", "audio/wave") else wav_problem(data)
    if problem:
        store.note_as(token, "invalid_audio")
        raise HTTPException(415, f"Audio {problem}. Nothing was changed.")
    sarvam = client()
    voice_timeout = setting("SARVAM_TIMEOUT_SECONDS", 15)
    try:
        stt = sarvam.speech_to_text.transcribe(
            file=("speech.wav", data, "audio/wav"),
            model="saaras:v4", mode="codemix", language_code=language_code,
            request_options={"timeout_in_seconds": voice_timeout, "max_retries": 0})
        heard = (stt.transcript or "").strip()
    except Exception as e:  # fail closed
        log_provider_error("speech_to_text", e)
        store.note_as(token, "speech_to_text_failed")
        raise HTTPException(502, SPEECH_DOWN)
    if heard:
        reply, state = store.voice_as(token, heard, request_gate(sarvam, token, heard), language_code)
    else:
        store.note_as(token, "no_speech")
        reply, state = ("आवाज़ सुनाई नहीं दी। कृपया दोबारा बोलें।" if language_code == "hi-IN" else "వినపడలేదు. మళ్ళీ చెప్పండి."), store.status()["state"]
    try:  # the change is already saved, so a speech failure must not hide it
        audio_out = sarvam.text_to_speech.convert(
            text=reply[:1000], language_code=language_code,
            model=TTS_MODEL, speaker=TTS_HI_SPEAKER if language_code == "hi-IN" else TTS_SPEAKER,
            request_options={"timeout_in_seconds": voice_timeout, "max_retries": 0}).audios[0]
    except Exception as e:
        log_provider_error("text_to_speech", e)
        audio_out = None
    return {"transcript": heard, "reply": reply, "state": state, "audio": audio_out}


@app.get("/operator")
def operator():
    return FileResponse("static/operator.html")


@app.get("/status")
def status(token: str = Depends(require("lineman", "operator", "crew"))):
    return store.status()


@app.get("/crew-status")
def crew_status(token: str = Depends(require("crew"))):
    """Crew members can see only their own confirmation status."""
    return store.crew_status_as(token)


@app.post("/clear")
def clear(token: str = Depends(require("crew"))):
    reply, state = store.clear_as(token)
    own = store.crew_status_as(token)
    return {"reply": reply, "state": state, "confirmed": own["confirmed"],
            "confirmed_at": own["confirmed_at"], "name": own["name"]}


@app.get("/dashboard")
def dashboard(token: str = Depends(require("operator"))):
    """Read-only operator dashboard snapshot, restricted to authenticated operators."""
    return store.dashboard_as(token)


@app.post("/decide/{action}")
def decision(action: str, token: str = Depends(require("operator"))):
    if not store.decide_as(token, action):
        raise HTTPException(409, "No verified request is waiting.")
    return store.status()

@app.get("/api/notifications")
def notifications(limit: int = 50, token: str = Depends(require("lineman", "operator", "crew"))):
    return store.notifications_as(token, limit)


@app.post("/api/notifications/{notification_id}/read")
def mark_notification_read(notification_id: int, token: str = Depends(require("lineman", "operator", "crew"))):
    if notification_id < 1 or not store.mark_notification_read_as(token, notification_id):
        raise HTTPException(404, "Notification not found.")
    return {"ok": True, "id": notification_id}


# Phase 6A account lifecycle. These routes are operator-only.
@app.get("/api/operator/users")
def operator_users(token: str = Depends(require("operator"))):
    return store.accounts_as(token)


@app.post("/api/operator/users/{account_id}/deactivate")
def deactivate_operator_user(account_id: int, token: str = Depends(require("operator"))):
    if account_id < 1:
        raise HTTPException(404, "Account not found.")
    return store.deactivate_account_as(token, account_id)


@app.post("/api/operator/users/{account_id}/pin")
def reset_operator_user_pin(account_id: int, pin: str = Body(embed=True, min_length=1, max_length=32),
                            token: str = Depends(require("operator"))):
    if account_id < 1:
        raise HTTPException(404, "Account not found.")
    return store.reset_account_pin_as(token, account_id, pin)



# Phase 6C — operator-managed crew roster for the latest synthetic permit.
@app.get("/api/operator/crew-candidates")
def operator_crew_candidates(token: str = Depends(require("operator"))):
    return store.crew_candidates_as(token)


@app.get("/api/operator/permit-crew")
def operator_permit_crew(token: str = Depends(require("operator"))):
    return store.permit_crew_as(token)


@app.put("/api/operator/permit-crew")
def update_operator_permit_crew(account_ids: list[int] = Body(embed=True),
                                token: str = Depends(require("operator"))):
    return store.replace_permit_crew_as(token, account_ids)


# Phase 5–9 read-only operator projections. These endpoints do not approve,
# return, clear, switch, energize, or otherwise mutate a permit.
import reporting


def _operator_read(token, fn):
    store.user(token, ("operator",))
    db = store._connect()
    try:
        return fn(db)
    finally:
        db.close()


@app.get("/api/operator/permits")
def permit_history(limit: int = 100, token: str = Depends(require("operator"))):
    return {"items": _operator_read(token, lambda db: reporting.permit_history(db, limit))}


@app.get("/api/operator/feeders")
def feeder_board(token: str = Depends(require("operator"))):
    return {"items": _operator_read(token, reporting.feeder_board)}




@app.get("/api/operator/reports/summary")
def report_summary(token: str = Depends(require("operator"))):
    return _operator_read(token, reporting.report_summary)


@app.get("/api/operator/reports/permits.csv")
def export_permits(token: str = Depends(require("operator"))):
    body = _operator_read(token, reporting.permit_csv)
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=lc-kavach-permits.csv"})


@app.get("/api/operator/reports/audit.csv")
def export_audit(token: str = Depends(require("operator"))):
    body = _operator_read(token, reporting.audit_csv)
    return Response(body, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=lc-kavach-audit.csv"})


# Sarvam-105B operator summary: bounded read-only snapshot, advisory output only.
import operator_summary


def _operator_summary_snapshot(db):
    summary = reporting.report_summary(db)
    feeders = reporting.feeder_board(db)
    permits = reporting.permit_history(db, 100)
    events = reporting.audit_history(db, 10)
    safe_events = [
        {key: event[key] for key in ("permit_id", "action", "from_state", "to_state", "created_at")}
        for event in events
    ]
    safe_feeders = [
        {key: feeder[key] for key in (
            "feeder_name", "open_permits", "returning_permits",
            "crew_confirmations_required", "crew_confirmations_recorded")}
        for feeder in feeders
    ]
    safe_permits = []
    for permit in permits:
        required = int(permit["crew_required"])
        confirmed = int(permit["crew_confirmed"])
        state = str(permit["state"])
        safe_permits.append({
            "permit_id": int(permit["id"]),
            "feeder": str(permit["feeder_name"]),
            "section": int(permit["section"]),
            "workflow_state": state,
            "assigned_crew_count": required,
            "recorded_clear_confirmations": confirmed,
            "return_confirmations_missing": max(0, required - confirmed) if state == "RETURNING" else 0,
            "recorded_review_flag": "RECORDED_MISMATCH_STATE" if state == "MISMATCH" else None,
        })
    snapshot = json.dumps({
        "scope": "SYNTHETIC_DEMO_ONLY",
        "permit_count": summary["permit_count"],
        "permit_states": summary["permit_states"],
        "open_permit_count": summary["open_permit_count"],
        "audit_event_count": summary["audit_event_count"],
        "feeders": safe_feeders,
        "permits": safe_permits,
        "latest_audit_events": safe_events,
    }, ensure_ascii=False, separators=(",", ":"))
    return snapshot[:16000]


@app.get("/api/operator/ai-summary/config")
def operator_ai_summary_config(token: str = Depends(require("operator"))):
    enabled = os.getenv("LC_OPERATOR_AI_SUMMARY_ENABLED", "off").strip().lower() in {"1", "true", "on", "yes"}
    return {"enabled": enabled, "model": operator_summary.MODEL, "scope": "SYNTHETIC_DEMO_ONLY"}


@app.post("/api/operator/ai-summary")
def generate_operator_ai_summary(token: str = Depends(require("operator"))):
    if os.getenv("LC_OPERATOR_AI_SUMMARY_ENABLED", "off").strip().lower() not in {"1", "true", "on", "yes"}:
        raise HTTPException(503, "AI summary is disabled by server configuration.")
    if not limiter.allow(("operator_ai_summary", token), setting("RATE_OPERATOR_AI_SUMMARY_PER_MIN", 3)):
        raise HTTPException(429, "Too many AI summary requests. Wait a minute.")
    try:
        snapshot = _operator_read(token, _operator_summary_snapshot)
        result = operator_summary.summarize(client(), snapshot)
    except operator_summary.SummaryUnavailable as exc:
        log_operator_summary_error("operator_summary", exc)
        raise HTTPException(503, str(exc)) from None
    except Exception:
        raise HTTPException(
            503, "AI summary is temporarily unavailable. No permit data was changed."
        ) from None
    return {"model": operator_summary.MODEL, "scope": "SYNTHETIC_DEMO_ONLY",
            "summary": result.model_dump(), "advisory_only": True,
            "electrical_safety_assessment": False}


# Mayura translation is operator-only, advisory text assistance. It never touches permit state.
import translation

class TranslationRequest(BaseModel):
    text: str = Field(min_length=1, max_length=1000)
    source_language_code: str = Field(default="auto", max_length=8)
    target_language_code: str = Field(min_length=5, max_length=5)
    mode: str = Field(default="formal", max_length=32)
    output_script: str = Field(default="fully-native", max_length=32)
    numerals_format: str = Field(default="international", max_length=16)
    speaker_gender: str | None = Field(default=None, max_length=6)

@app.get("/api/operator/translation/config")
def operator_translation_config(token: str = Depends(require("operator"))):
    enabled = os.getenv("LC_MAYURA_ENABLED", "off").strip().lower() in {"1", "true", "on", "yes"}
    return {"enabled": enabled, "model": translation.MODEL,
            "languages": translation.LANGUAGES, "source_languages": translation.SOURCE_LANGUAGES,
            "modes": sorted(translation.MODES), "output_scripts": sorted(translation.OUTPUT_SCRIPTS),
            "numerals_formats": sorted(translation.NUMERALS_FORMATS), "max_characters": 1000}

@app.post("/api/operator/translate")
def operator_translate(payload: TranslationRequest, token: str = Depends(require("operator"))):
    # Validate enums before making a billable provider call.
    if payload.source_language_code not in translation.SOURCE_LANGUAGES:
        raise HTTPException(422, "Unsupported source language.")
    if payload.target_language_code not in translation.LANGUAGES:
        raise HTTPException(422, "Unsupported target language.")
    if payload.source_language_code == payload.target_language_code:
        raise HTTPException(422, "Source and target languages must differ.")
    if payload.mode not in translation.MODES:
        raise HTTPException(422, "Unsupported translation style.")
    if payload.output_script not in translation.OUTPUT_SCRIPTS:
        raise HTTPException(422, "Unsupported output script.")
    if payload.numerals_format not in translation.NUMERALS_FORMATS:
        raise HTTPException(422, "Unsupported numeral format.")
    if payload.speaker_gender is not None and payload.speaker_gender not in translation.SPEAKER_GENDERS:
        raise HTTPException(422, "Unsupported speaker gender.")
    if not payload.text.strip() or "\x00" in payload.text:
        raise HTTPException(422, "Enter non-empty text without null characters.")
    try:
        result = translation.translate_text(
            text=payload.text.strip(), source_language_code=payload.source_language_code,
            target_language_code=payload.target_language_code, mode=payload.mode,
            output_script=payload.output_script, numerals_format=payload.numerals_format,
            speaker_gender=payload.speaker_gender)
    except translation.TranslationUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    # Record only that an operator used translation. Never persist the text or result.
    store.operator_event_as(token, "mayura_translation_completed")
    return result


# Phase 9 reporting endpoints. All projections are operator-only and read-only.
@app.get("/api/operator/permits/{permit_id}/timeline")
def operator_permit_timeline(permit_id: int, token: str = Depends(require("operator"))):
    if permit_id < 1:
        raise HTTPException(422, "permit_id must be a positive integer.")
    result = _operator_read(token, lambda db: reporting.permit_timeline(db, permit_id))
    if result is None:
        raise HTTPException(404, "Permit not found.")
    return result


@app.get("/api/operator/reports/operator-activity")
def operator_activity_report(from_date: str | None = Query(default=None, max_length=10),
                             to_date: str | None = Query(default=None, max_length=10),
                             limit: int = Query(default=100, ge=1, le=500),
                             token: str = Depends(require("operator"))):
    try:
        return _operator_read(token, lambda db: reporting.operator_activity(
            db, from_date=from_date, to_date=to_date, limit=limit))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.get("/api/operator/reports/analytics")
def operator_analytics_report(from_date: str | None = Query(default=None, max_length=10),
                              to_date: str | None = Query(default=None, max_length=10),
                              token: str = Depends(require("operator"))):
    try:
        return _operator_read(token, lambda db: reporting.analytics(
            db, from_date=from_date, to_date=to_date))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None


@app.get("/api/operator/reports/permits.pdf")
def export_permits_pdf(token: str = Depends(require("operator"))):
    body = _operator_read(token, reporting.permits_pdf)
    return Response(body, media_type="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=lc-kavach-permits.pdf"})


@app.get("/api/operator/reports/audit.pdf")
def export_audit_pdf(token: str = Depends(require("operator"))):
    body = _operator_read(token, reporting.audit_pdf)
    return Response(body, media_type="application/pdf",
                    headers={"Content-Disposition": "attachment; filename=lc-kavach-audit.pdf"})


@app.get("/api/operator/audit")
def searchable_operator_audit(q: str | None = Query(default=None, max_length=100),
                              action: str | None = Query(default=None, max_length=80),
                              actor: str | None = Query(default=None, max_length=80),
                              permit_id: int | None = Query(default=None, ge=1),
                              from_date: str | None = Query(default=None, max_length=10),
                              to_date: str | None = Query(default=None, max_length=10),
                              limit: int = Query(default=100, ge=1, le=500),
                              offset: int = Query(default=0, ge=0, le=100_000),
                              token: str = Depends(require("operator"))):
    try:
        return _operator_read(token, lambda db: reporting.searchable_audit(
            db, q=q, action=action, actor=actor, permit_id=permit_id,
            from_date=from_date, to_date=to_date, limit=limit, offset=offset))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
