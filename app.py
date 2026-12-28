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
import json
import demo_config
import extraction
import prism_check
import rules
import personality
from auth import AuthError, AuthStore
from security import Guard, RateLimiter, is_https_request, log_dictate_error, log_document_ai_error, log_operator_summary_error, log_provider_error, setting, wav_problem

SESSION_COOKIE = "lc_session"
CSRF_COOKIE = "lc_csrf"
CSRF_HEADER = "x-csrf-token"
log = logging.getLogger("lckavach")

load_dotenv()
TTS_MODEL = os.getenv("TTS_MODEL", "bulbul:v4-flash")
TTS_SPEAKER = os.getenv("TTS_SPEAKER", "kavitha_te_conversation")
TTS_HI_SPEAKER = os.getenv("TTS_HI_SPEAKER", "aparna_hi_customer")
TTS_EN_SPEAKER = os.getenv("TTS_EN_SPEAKER", "simran_en_customer")
TTS_SPEAKERS = {"te-IN": TTS_SPEAKER, "hi-IN": TTS_HI_SPEAKER, "en-IN": TTS_EN_SPEAKER}
SUPPORTED_VOICE_LANGUAGES = ("te-IN", "hi-IN", "en-IN")
app = FastAPI(title="LC Kavach", docs_url=None, redoc_url=None, openapi_url=None)
limiter = RateLimiter()
app.add_middleware(Guard, limiter=limiter)
SPEECH_DOWN = "Speech service is unavailable. Nothing was changed. Follow the manual procedure."
store = AuthStore(os.getenv("LC_DB", "lc_kavach.db"))
if demo_config.show_demo_pins():
    store.sync_demo_pins(demo_config.configured_demo_pins())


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


@app.get("/api/demo-accounts")
def demo_accounts(workspace: str | None = Query(default=None)):
    """Public demo credentials card source. Returns empty/disabled unless LC_SHOW_DEMO_PINS=on."""
    if workspace not in (None, "field", "operator"):
        raise HTTPException(422, "Invalid workspace filter.")
    return store.demo_accounts_public(workspace)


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


@app.get("/vad.js")
def vad_js():
    return FileResponse("static/vad.js")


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
            if reason is None and prism_check.is_enabled():
                if limiter.allow(("prism", token), setting("RATE_PRISM_PER_MIN", 20)):
                    prism_veto, prism_detail = prism_check.check_request(sarvam, heard)
                    result = (prism_veto, found.model_dump_json(), prism_detail)
                else:
                    rl_detail = prism_check._safe_audit("rate_limited")
                    result = (None, found.model_dump_json(), rl_detail)
            else:
                result = (f"extraction_blocked:{reason}" if reason else None, found.model_dump_json())
        except extraction.ExtractionError as e:
            log_provider_error("extraction", e)
            result = (f"extraction_blocked:{e.reason}", None)
    return lambda: result


@app.post("/voice")
def voice(audio: UploadFile = File(...), language_code: str = Form("te-IN"),
          token: str = Depends(require("lineman", "crew"))):
    if language_code not in SUPPORTED_VOICE_LANGUAGES:
        raise HTTPException(422, "Choose Telugu, Hindi, or English voice input.")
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
    reason_code = None
    response_kind = "workflow"
    celebrate = None
    prism_status = "flag_off" if not prism_check.is_enabled() else "not_run"
    if heard:
        db_pre = store._connect()
        try:
            pre_event_id = db_pre.execute("SELECT COALESCE(MAX(id),0) FROM events").fetchone()[0]
        finally:
            db_pre.close()
        skip_gate = (
            rules.classify_status_query(heard) is not None
            or rules.classify_personality(heard) is not None
        )
        gate = None if skip_gate else request_gate(sarvam, token, heard)
        reply, state = store.voice_as(token, heard, gate, language_code)
        db_post = store._connect()
        try:
            new_rows = db_post.execute(
                "SELECT action, from_state, to_state, detail FROM events WHERE id>? ORDER BY id",
                (pre_event_id,),
            ).fetchall()
        finally:
            db_post.close()
        for ev_action, ev_from, ev_to, ev_detail in new_rows:
            if ev_action == "prism_check" and ev_detail:
                try:
                    prism_status = json.loads(ev_detail).get("verdict", prism_status)
                except ValueError:
                    pass
            elif ev_action == "status_query":
                response_kind = "status_query"
            elif ev_action and ev_action.startswith("personality_"):
                response_kind = ev_action[len("personality_"):]
            else:
                if ev_action == "returned":
                    response_kind = "returned_well_done"
                    celebrate = "returned"
                elif ev_action == "readback_ok":
                    response_kind = "readback_ok"
                code = rules.blocked_reason_code(ev_action, heard, ev_from, ev_to, language_code)
                if code:
                    reason_code = code
                    response_kind = "blocked_reason"
    else:
        store.note_as(token, "no_speech")
        uid = store.user(token, ("lineman", "crew"))[0]
        reply = personality.sorry_reply(
            "silence", language_code, store.personality.next_sorry_opener(f"u:{uid}")
        )
        state = store.status()["state"]
        reason_code = "UNCLEAR_OR_SILENCE"
        response_kind = "blocked_reason"
    try:  # the change is already saved, so a speech failure must not hide it
        audio_out = sarvam.text_to_speech.convert(
            text=reply[:1000], language_code=language_code,
            model=TTS_MODEL, speaker=TTS_SPEAKERS.get(language_code, TTS_SPEAKER),
            request_options={"timeout_in_seconds": voice_timeout, "max_retries": 0}).audios[0]
    except Exception as e:
        log_provider_error("text_to_speech", e)
        audio_out = None
    return {
        "transcript": heard,
        "reply": reply,
        "state": state,
        "audio": audio_out,
        "reason_code": reason_code,
        "response_kind": response_kind,
        "celebrate": celebrate,
        "prism_status": prism_status,
    }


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


@app.get("/api/field/overview")
def field_overview(token: str = Depends(require("lineman", "operator", "crew"))):
    """Read-only workflow confirmation and feeder overview scoped safely by role."""
    return store.field_overview_as(token)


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


@app.get("/api/operator/storage")
def operator_storage_status(token: str = Depends(require("operator"))):
    """Safe storage persistence metadata and demo-reset flag status (no filesystem paths)."""
    reset_enabled = os.getenv("LC_ALLOW_DEMO_RESET", "off").strip().lower() in {"1", "true", "on", "yes"}
    return {**store.storage_status(), "demo_reset_enabled": reset_enabled}


@app.post("/api/operator/demo-reset")
def operator_demo_reset(token: str = Depends(require("operator"))):
    """Flag-gated operator reset: cancels open synthetic permits while preserving all rows & audit."""
    return store.demo_reset_as(token)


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


# Mayura translation, Document AI cross-check, and Sarvam Dictate shift notes
# are operator-only advisory tools. None of them touch LC permit state.
import dictate_notes
import translation
import document_ai


class DictateNoteRequest(BaseModel):
    note_text: str = Field(min_length=1, max_length=dictate_notes.MAX_NOTE_CHARS)
    language_code: str = Field(default="en-IN", max_length=16)
    permit_id: int | None = Field(default=None, ge=1)
    source_model: str | None = Field(default=None, max_length=64)


@app.get("/api/operator/dictate/config")
def operator_dictate_config(token: str = Depends(require("operator"))):
    return {
        "enabled": dictate_notes.is_enabled(),
        "model": dictate_notes.pinned_model() or dictate_notes.MODEL_LABEL,
        "endpoint": dictate_notes.ENDPOINT,
        "max_bytes": dictate_notes.max_bytes(),
        "max_seconds": dictate_notes.MAX_SECONDS,
        "max_note_chars": dictate_notes.MAX_NOTE_CHARS,
        "languages": dictate_notes.SUPPORTED_LANGUAGES,
        "modes": dictate_notes.SUPPORTED_MODES,
        "accepted_types": sorted(dictate_notes.ALLOWED_EXTENSIONS),
        "vocabulary_terms": dictate_notes.vocabulary_summary(),
        "scope": "SYNTHETIC_DEMO_ONLY",
    }


@app.post("/api/operator/dictate")
def operator_dictate(
    audio: UploadFile = File(...),
    language_code: str = Form("en-IN"),
    mode: str = Form("codemix"),
    token: str = Depends(require("operator")),
):
    if not dictate_notes.is_enabled():
        try:
            audio.file.close()
        except Exception:
            pass
        raise HTTPException(503, "Sarvam Dictate is disabled by server configuration.")
    if not limiter.allow(("operator_dictate", token), setting("RATE_DICTATE_PER_MIN", 10)):
        try:
            audio.file.close()
        except Exception:
            pass
        raise HTTPException(429, "Too many dictation requests. Wait a minute.")
    if language_code not in dictate_notes.SUPPORTED_LANGUAGES:
        try:
            audio.file.close()
        except Exception:
            pass
        raise HTTPException(422, "Unsupported dictation language.")
    if mode not in dictate_notes.SUPPORTED_MODES:
        try:
            audio.file.close()
        except Exception:
            pass
        raise HTTPException(422, "Unsupported dictation mode.")

    limit = dictate_notes.max_bytes()
    try:
        data = audio.file.read(limit + 1)
    finally:
        try:
            audio.file.close()
        except Exception:
            pass

    try:
        meta = dictate_notes.validate_audio_upload(
            data, audio.filename, audio.content_type, size_limit=limit
        )
    except dictate_notes.DictateValidationError as exc:
        raise HTTPException(exc.status, str(exc)) from None

    try:
        result = dictate_notes.transcribe_shift_note(
            data,
            meta["canonical_filename"],
            meta["media_type"],
            language_code=language_code,
            mode=mode,
            timeout=dictate_notes.timeout_seconds(),
        )
    except dictate_notes.DictateUnavailable as exc:
        log_dictate_error("dictate", exc)
        raise HTTPException(exc.status, str(exc)) from None

    # Audit category and metadata only — never store audio, transcript, or dictated text in events.
    audit_detail = (
        f"provider={result['model']}; lang={language_code}; mode={mode}; "
        f"degraded={result['degraded'] or 'none'}; audio=not_stored; content=not_stored"
    )
    store.operator_event_as(token, "dictate_transcribed", detail=audit_detail)
    return result


@app.get("/api/operator/dictate/notes")
def operator_dictate_notes_list(
    limit: int = Query(default=50, ge=1, le=200),
    token: str = Depends(require("operator")),
):
    return {"items": store.list_operator_notes_as(token, limit), "append_only": True}


@app.post("/api/operator/dictate/notes", status_code=201)
def operator_dictate_notes_save(
    payload: DictateNoteRequest,
    token: str = Depends(require("operator")),
):
    return store.add_operator_note_as(
        token,
        note_text=payload.note_text,
        language_code=payload.language_code,
        permit_id=payload.permit_id,
        source_model=payload.source_model,
    )


def _latest_permit_for_doc_check(db):
    row = db.execute(
        "SELECT p.id, p.feeder_id, f.name, p.section, p.state, p.created_at "
        "FROM permits p JOIN feeders f ON f.id=p.feeder_id "
        "ORDER BY p.id DESC LIMIT 1"
    ).fetchone()
    if not row:
        return None, []
    pid, feeder_id, feeder_name, section, state, created_at = row
    crew = [
        name for (name,) in db.execute(
            "SELECT u.name FROM permit_crew c JOIN users u ON u.id=c.user_id "
            "WHERE c.permit_id=? ORDER BY u.name", (pid,)
        ).fetchall()
    ]
    return {
        "id": pid,
        "feeder_id": feeder_id,
        "feeder_name": feeder_name,
        "section": section,
        "state": state,
        "created_at": created_at,
    }, crew


@app.get("/api/operator/document-ai/config")
def operator_document_ai_config(token: str = Depends(require("operator"))):
    return {
        "enabled": document_ai.is_enabled(),
        "model": document_ai.MODEL,
        "max_bytes": document_ai.max_bytes(),
        "max_pages": document_ai.max_pages(),
        "accepted_types": sorted(document_ai.ALLOWED_EXTENSIONS),
        "languages": document_ai.SUPPORTED_LANGUAGES,
        "min_confidence": document_ai.min_confidence(),
        "scope": "SYNTHETIC_DEMO_ONLY",
    }


@app.get("/api/operator/document-ai/sample/{kind}")
def operator_document_ai_sample(kind: str, token: str = Depends(require("operator"))):
    if kind not in {"matching", "mismatch"}:
        raise HTTPException(404, "Sample not found.")
    permit, crew = _operator_read(token, _latest_permit_for_doc_check)
    body = document_ai.build_synthetic_sample_pdf(kind, permit, crew)
    return Response(
        body,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename=synthetic-lc-{kind}.pdf"},
    )


@app.post("/api/operator/document-check")
def operator_document_check(
    file: UploadFile = File(...),
    language: str = Form("en-IN"),
    token: str = Depends(require("operator")),
):
    if not document_ai.is_enabled():
        try:
            file.file.close()
        except Exception:
            pass
        raise HTTPException(503, "Document AI cross-check is disabled by server configuration.")
    if language not in document_ai.SUPPORTED_LANGUAGES:
        try:
            file.file.close()
        except Exception:
            pass
        raise HTTPException(422, "Unsupported document language.")

    limit = document_ai.max_bytes()
    try:
        data = file.file.read(limit + 1)
    finally:
        try:
            file.file.close()
        except Exception:
            pass

    try:
        meta = document_ai.validate_upload(
            data, file.filename, file.content_type,
            size_limit=limit, page_limit=document_ai.max_pages(),
        )
    except document_ai.DocumentValidationError as exc:
        raise HTTPException(exc.status, str(exc)) from None

    permit, assigned_crew = _operator_read(token, _latest_permit_for_doc_check)
    try:
        extracted = document_ai.extract_document(
            data,
            meta["canonical_filename"],
            meta["media_type"],
            language=language,
            timeout=setting("SARVAM_TIMEOUT_SECONDS", 15),
        )
    except document_ai.DocumentAIUnavailable as exc:
        log_document_ai_error("document_ai", exc)
        raise HTTPException(exc.status, str(exc)) from None

    comparison = document_ai.compare_with_permit(extracted, permit, assigned_crew)
    audit_detail = (
        f"provider={document_ai.MODEL}; verdict={comparison['verdict']}; "
        f"matched={','.join(comparison['matched_fields']) or 'none'}; "
        f"mismatched={','.join(comparison['mismatched_fields']) or 'none'}; "
        f"missing={','.join(comparison['missing_fields']) or 'none'}; content=not_stored"
    )
    store.operator_event_as(token, "document_ai_check_completed", detail=audit_detail)

    return {
        "model": document_ai.MODEL,
        "scope": "SYNTHETIC_DEMO_ONLY",
        "verdict": comparison["verdict"],
        "reasons": comparison["reasons"],
        "field_checks": comparison["field_checks"],
        "pages_total": extracted.get("pages_total") or meta["estimated_pages"],
        "job_status": extracted.get("job_status", "completed"),
        "permit_ref": (
            {"id": permit["id"], "state": permit["state"],
             "feeder_name": permit["feeder_name"], "feeder_id": permit["feeder_id"],
             "section": permit["section"]}
            if permit else None
        ),
        "advisory_only": True,
        "electrical_safety_assessment": False,
        "content_stored": False,
    }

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
