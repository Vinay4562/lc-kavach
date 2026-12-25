"""LC Kavach: voice request and read-back check."""
import os
import sqlite3
from dotenv import load_dotenv
from fastapi import Body, Depends, FastAPI, File, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from sarvamai import SarvamAI
import extraction
from auth import AuthError, AuthStore
from security import Guard, RateLimiter, log_provider_error, setting, wav_problem

load_dotenv()
TTS_MODEL = os.getenv("TTS_MODEL", "bulbul:v4-flash")
TTS_SPEAKER = os.getenv("TTS_SPEAKER", "kavitha_te_conversation")
app = FastAPI(title="LC Kavach", docs_url=None, redoc_url=None, openapi_url=None)
limiter = RateLimiter()
app.add_middleware(Guard, limiter=limiter)
SPEECH_DOWN = "Speech service is unavailable. Nothing was changed. Follow the manual procedure."
store = AuthStore(os.getenv("LC_DB", "lc_kavach.db"))


@app.exception_handler(sqlite3.Error)
def database_error(request, exc):
    return JSONResponse({"detail": "Database error. Nothing was changed. Follow the manual procedure."}, 503)


@app.exception_handler(AuthError)
def auth_error(request, exc):
    return JSONResponse({"detail": exc.detail}, exc.status)


def bearer(authorization: str = Header("")) -> str:
    return authorization.removeprefix("Bearer ")


def require(*roles):
    def check(token: str = Depends(bearer)):
        store.user(token, roles)
        return token
    return check


@app.post("/login")
def login(name: str = Body(), pin: str = Body()):
    return store.login(name, pin)


@app.post("/logout")
def logout(token: str = Depends(bearer)):
    store.logout(token)
    return {"ok": True}


@app.get("/auth.js")
def auth_js():
    return FileResponse("static/auth.js")


def client() -> SarvamAI:
    key = os.getenv("SARVAM_API_KEY")
    if not key:
        log_provider_error("configuration", RuntimeError("SARVAM_API_KEY is missing"))
        raise HTTPException(503, SPEECH_DOWN)
    return SarvamAI(api_subscription_key=key)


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
def voice(audio: UploadFile = File(...), token: str = Depends(require("lineman", "crew"))):
    data = audio.file.read()
    if len(data) > setting("MAX_AUDIO_BYTES", 1_000_000):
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
    try:
        stt = sarvam.speech_to_text.transcribe(
            file=("speech.wav", data, "audio/wav"),
            model="saaras:v4", mode="codemix", language_code="te-IN")
        heard = (stt.transcript or "").strip()
    except Exception as e:  # fail closed
        log_provider_error("speech_to_text", e)
        store.note_as(token, "speech_to_text_failed")
        raise HTTPException(502, SPEECH_DOWN)
    if heard:
        reply, state = store.voice_as(token, heard, request_gate(sarvam, token, heard))
    else:
        store.note_as(token, "no_speech")
        reply, state = "వినపడలేదు. మళ్ళీ చెప్పండి.", store.status()["state"]
    try:  # the change is already saved, so a speech failure must not hide it
        audio_out = sarvam.text_to_speech.convert(
            text=reply[:1000], language_code="te-IN",
            model=TTS_MODEL, speaker=TTS_SPEAKER).audios[0]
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
def reset_operator_user_pin(account_id: int, pin: str = Body(embed=True),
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
from fastapi.responses import Response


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


@app.get("/api/operator/audit")
def audit_history(limit: int = 250, token: str = Depends(require("operator"))):
    return {"items": _operator_read(token, lambda db: reporting.audit_history(db, limit))}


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
