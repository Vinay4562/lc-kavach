"""Phase 11 security and reliability regression tests (synthetic data only)."""
import csv
import io
import sqlite3
import threading
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

import app as web
import auth
import reporting
import security
from conftest import GOOD, WAV, reply

PINS = {
    "Demo Lineman": "111222",
    "Demo Operator": "333444",
    "Ramesh": "555666",
    "Suresh": "777888",
    "Mahesh": "999000",
}
ASK = "feeder number two pole 5 ki LC kavali"


@pytest.fixture
def env(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "sec.db")
    for name, pin in PINS.items():
        store.set_pin(name, pin)
    monkeypatch.setattr(web, "store", store)
    http = TestClient(web.app, raise_server_exceptions=False)

    def bearer(name):
        return {"Authorization": "Bearer " + store.login(name, PINS[name])["token"]}

    def cookie_client(name, https=False):
        headers = {"X-Forwarded-Proto": "https"} if https else {}
        c = TestClient(web.app, raise_server_exceptions=False)
        res = c.post("/login", json={"name": name, "pin": PINS[name]}, headers=headers)
        assert res.status_code == 200
        return c, res, res.json()["csrf_token"]

    return NS(store=store, http=http, bearer=bearer, cookie_client=cookie_client)


def _create_returning(store):
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    operator = store.login("Demo Operator", PINS["Demo Operator"])["token"]
    store.voice_as(lineman, ASK)
    store.voice_as(lineman, "feeder 2 pole 5")
    assert store.decide_as(operator, "approve") is True
    store.voice_as(lineman, "LC return")
    return lineman, operator


def _uid(store, name):
    with sqlite3.connect(store.path) as db:
        return db.execute("SELECT id FROM users WHERE name=?", (name,)).fetchone()[0]


# --- Authentication & Session / Cookie Security ---

def test_login_validation_and_generic_error_on_wrong_pin_or_inactive(env):
    assert env.http.post("/login", json={"name": "", "pin": "111222"}).status_code == 422
    assert env.http.post("/login", json={"name": "Ramesh", "pin": ""}).status_code == 422
    assert env.http.post("/login", json={"name": "A" * 65, "pin": "111222"}).status_code == 422
    assert env.http.post("/login", json={"name": "Ramesh", "pin": "1" * 33}).status_code == 422
    assert env.http.post("/login", json={"name": "Ramesh", "pin": 555666}).status_code == 422

    # Wrong PIN on unknown user, active user, and inactive user all return generic 401.
    op_tok = env.store.login("Demo Operator", PINS["Demo Operator"])["token"]
    env.store.deactivate_account_as(op_tok, _uid(env.store, "Mahesh"))
    r_unknown = env.http.post("/login", json={"name": "Nobody", "pin": "000000"})
    r_active = env.http.post("/login", json={"name": "Ramesh", "pin": "000000"})
    r_inactive_wrong = env.http.post("/login", json={"name": "Mahesh", "pin": "000000"})
    assert r_unknown.status_code == r_active.status_code == r_inactive_wrong.status_code == 401
    assert r_unknown.json()["detail"] == r_active.json()["detail"] == r_inactive_wrong.json()["detail"] == "Wrong name or PIN."

    # Valid PIN on deactivated user is still refused.
    r_inactive_right = env.http.post("/login", json={"name": "Mahesh", "pin": PINS["Mahesh"]})
    assert r_inactive_right.status_code == 401


def test_cookie_attributes_http_vs_https_and_session_rotation(env):
    c_http, res_http, csrf_http = env.cookie_client("Demo Operator", https=False)
    set_cookies_http = [v.lower() for v in res_http.headers.get_list("set-cookie")]
    session_cookie_http = next(x for x in set_cookies_http if x.startswith("lc_session="))
    csrf_cookie_http = next(x for x in set_cookies_http if x.startswith("lc_csrf="))
    assert "httponly" in session_cookie_http and "samesite=strict" in session_cookie_http
    assert "secure" not in session_cookie_http
    assert "httponly" not in csrf_cookie_http and "samesite=strict" in csrf_cookie_http

    # /api/session exposes metadata + csrf_token but never the raw session token.
    sess = c_http.get("/api/session")
    assert sess.status_code == 200
    assert sess.json()["name"] == "Demo Operator"
    assert sess.json()["role"] == "operator"
    assert "token" not in sess.json()
    assert res_http.json()["token"] not in sess.text

    # Re-authenticating with an existing cookie rotates and invalidates the old session.
    old_token = res_http.json()["token"]
    res_rotated = c_http.post("/login", json={"name": "Ramesh", "pin": PINS["Ramesh"]})
    assert res_rotated.status_code == 200
    assert env.http.get("/status", headers={"Authorization": "Bearer " + old_token}).status_code == 401

    # HTTPS requests set Secure flag and HSTS header.
    _, res_https, _ = env.cookie_client("Demo Lineman", https=True)
    set_cookies_https = [v.lower() for v in res_https.headers.get_list("set-cookie")]
    assert all("secure" in x for x in set_cookies_https)
    assert "strict-transport-security" in {k.lower() for k in res_https.headers}


def test_expired_session_row_is_deleted_and_invalid_auth_scheme_rejected(env, monkeypatch):
    tok = env.store.login("Ramesh", PINS["Ramesh"])["token"]
    with sqlite3.connect(env.store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 1
    later = auth.utcnow() + timedelta(minutes=16)
    monkeypatch.setattr(auth, "utcnow", lambda: later)
    assert env.http.get("/status", headers={"Authorization": "Bearer " + tok}).status_code == 401
    with sqlite3.connect(env.store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()[0] == 0

    assert env.http.get("/status", headers={"Authorization": "Basic abc123"}).status_code == 401
    assert env.http.get("/status", headers={"Authorization": "Bearer "}).status_code == 401


def test_csrf_required_for_cookie_mutations_and_logout(env):
    c, _, csrf = env.cookie_client("Demo Operator")
    # Safe GET works with cookie.
    assert c.get("/dashboard").status_code == 200
    # Mutating POST without CSRF header fails closed.
    assert c.post("/decide/approve").status_code == 403
    assert c.post("/logout").status_code == 403
    # Mismatched CSRF token also fails.
    assert c.post("/logout", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    # Matching CSRF token succeeds and invalidates session + clears cookies.
    out = c.post("/logout", headers={"X-CSRF-Token": csrf})
    assert out.status_code == 200
    assert c.get("/api/session").status_code == 401


def test_cross_origin_state_changing_requests_blocked(env):
    headers = {**env.bearer("Demo Operator"), "Origin": "https://evil.example"}
    assert env.http.post("/decide/approve", headers=headers).status_code == 403
    sec_fetch = {**env.bearer("Demo Operator"), "Sec-Fetch-Site": "cross-site"}
    assert env.http.post("/decide/approve", headers=sec_fetch).status_code == 403
    # Login CSRF from foreign origin is also blocked.
    assert env.http.post("/login", json={"name": "Ramesh", "pin": PINS["Ramesh"]},
                         headers={"Origin": "https://evil.example"}).status_code == 403


def test_admin_actions_record_target_account_id_without_credentials(env):
    op_headers = env.bearer("Demo Operator")
    ramesh_id = _uid(env.store, "Ramesh")
    res = env.http.post(f"/api/operator/users/{ramesh_id}/pin", headers=op_headers, json={"pin": "246810"})
    assert res.status_code == 200
    with sqlite3.connect(env.store.path) as db:
        action, detail = db.execute(
            "SELECT action, detail FROM events WHERE action='account_pin_reset' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert action == "account_pin_reset"
    assert f"target_account_id={ramesh_id}" in detail
    assert "246810" not in detail


# --- Authorization & Role Isolation ---

@pytest.mark.parametrize("method,path", [
    ("get", "/dashboard"),
    ("post", "/decide/approve"),
    ("post", "/decide/reject"),
    ("get", "/api/operator/users"),
    ("post", "/api/operator/users/1/deactivate"),
    ("post", "/api/operator/users/1/pin"),
    ("get", "/api/operator/crew-candidates"),
    ("get", "/api/operator/permit-crew"),
    ("put", "/api/operator/permit-crew"),
    ("get", "/api/operator/permits"),
    ("get", "/api/operator/permits/1/timeline"),
    ("get", "/api/operator/feeders"),
    ("get", "/api/operator/audit"),
    ("get", "/api/operator/reports/summary"),
    ("get", "/api/operator/reports/analytics"),
    ("get", "/api/operator/reports/operator-activity"),
    ("get", "/api/operator/reports/permits.csv"),
    ("get", "/api/operator/reports/audit.csv"),
    ("get", "/api/operator/reports/permits.pdf"),
    ("get", "/api/operator/reports/audit.pdf"),
    ("get", "/api/operator/translation/config"),
    ("post", "/api/operator/translate"),
    ("get", "/api/operator/ai-summary/config"),
    ("post", "/api/operator/ai-summary"),
])
def test_operator_endpoints_block_unauthenticated_and_non_operators(env, method, path):
    kwargs = {"json": {"pin": "123456"}} if path.endswith("/pin") else (
        {"json": {"account_ids": [3]}} if path.endswith("/permit-crew") and method == "put" else (
            {"json": {"text": "hi", "target_language_code": "te-IN"}} if path.endswith("/translate") else {}
        )
    )
    assert getattr(env.http, method)(path, **kwargs).status_code == 401
    for role_user in ("Demo Lineman", "Ramesh"):
        assert getattr(env.http, method)(path, headers=env.bearer(role_user), **kwargs).status_code == 403


# --- Permit & Crew Workflow Integrity & Concurrency ---

def test_invalid_transitions_and_repeated_approval_fail_closed(env):
    op_h = env.bearer("Demo Operator")
    lineman_h = env.bearer("Demo Lineman")
    # Cannot approve when IDLE.
    assert env.http.post("/decide/approve", headers=op_h).status_code == 409
    assert env.http.post("/decide/unknown", headers=op_h).status_code == 409

    # Move to APPROVAL.
    env.store.voice_as(env.store.login("Demo Lineman", PINS["Demo Lineman"])["token"], ASK)
    env.store.voice_as(env.store.login("Demo Lineman", PINS["Demo Lineman"])["token"], "feeder 2 pole 5")
    assert env.http.post("/decide/approve", headers=op_h).status_code == 200
    # Repeated approval fails with 409 and state stays ACTIVE.
    assert env.http.post("/decide/approve", headers=op_h).status_code == 409
    assert env.http.get("/status", headers=lineman_h).json()["state"] == "ACTIVE"


def test_inactive_default_crew_excluded_and_zero_active_crew_fails_closed(env):
    op_tok = env.store.login("Demo Operator", PINS["Demo Operator"])["token"]
    lineman_tok = env.store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    env.store.deactivate_account_as(op_tok, _uid(env.store, "Mahesh"))
    env.store.voice_as(lineman_tok, ASK)
    with sqlite3.connect(env.store.path) as db:
        assigned = [r[0] for r in db.execute(
            "SELECT u.name FROM permit_crew c JOIN users u ON u.id=c.user_id ORDER BY u.name"
        ).fetchall()]
    assert assigned == ["Ramesh", "Suresh"]

    # Cancel the open permit, then deactivate remaining crew; creation must fail closed.
    env.store.voice_as(lineman_tok, "cancel")
    env.store.deactivate_account_as(op_tok, _uid(env.store, "Ramesh"))
    env.store.deactivate_account_as(op_tok, _uid(env.store, "Suresh"))
    with pytest.raises(sqlite3.IntegrityError):
        env.store.voice_as(lineman_tok, ASK)
    assert env.store.status()["state"] == "IDLE"


def test_unassigned_crew_cannot_confirm_via_clear_or_voice(env):
    lineman_tok = env.store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    op_tok = env.store.login("Demo Operator", PINS["Demo Operator"])["token"]
    env.store.voice_as(lineman_tok, ASK)
    env.store.voice_as(lineman_tok, "feeder 2 pole 5")
    env.store.replace_permit_crew_as(op_tok, [_uid(env.store, "Ramesh"), _uid(env.store, "Mahesh")])
    env.store.decide_as(op_tok, "approve")
    env.store.voice_as(lineman_tok, "LC return")

    assert env.http.post("/clear", headers=env.bearer("Suresh")).status_code == 403
    env.store.voice_as(env.store.login("Suresh", PINS["Suresh"])["token"], "Suresh clear")
    assert env.store.status()["cleared"] == []
    assert env.store.status()["state"] == "RETURNING"


def test_concurrent_crew_confirmations_stay_consistent(env):
    _create_returning(env.store)
    tokens = [env.store.login(n, PINS[n])["token"] for n in ("Ramesh", "Suresh", "Mahesh")]
    errors = []

    def confirm(tok):
        try:
            env.store.clear_as(tok)
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=confirm, args=(t,)) for t in tokens]
    for th in threads:
        th.start()
    for th in threads:
        th.join()

    assert errors == []
    assert env.store.status()["state"] == "RETURNED"
    assert set(env.store.status()["cleared"]) == {"Ramesh", "Suresh", "Mahesh"}


# --- Input Validation, Injection, Rate Limiting & Body Cap ---

def test_put_body_limit_and_invalid_json_and_query_bounds(env):
    op_h = env.bearer("Demo Operator")
    huge = {"account_ids": list(range(1, 3000))}
    assert env.http.put("/api/operator/permit-crew", headers=op_h, json=huge).status_code == 413
    assert env.http.post("/login", headers={"Content-Type": "application/json"},
                         content=b"{bad json").status_code == 422

    # SQL injection payload stays harmlessly parameterized.
    sqli = "' OR 1=1; DROP TABLE events; --"
    res = env.http.get("/api/operator/audit", headers=op_h, params={"q": sqli})
    assert res.status_code == 200 and res.json()["items"] == []
    # LIKE wildcard '%' matches literal '%' only, not all rows.
    wild = env.http.get("/api/operator/audit", headers=op_h, params={"q": "%"})
    assert wild.status_code == 200 and wild.json()["total"] == 0

    # Strict query parameter bounds.
    assert env.http.get("/api/operator/audit", headers=op_h, params={"q": "a" * 101}).status_code == 422
    assert env.http.get("/api/operator/audit", headers=op_h, params={"limit": 0}).status_code == 422
    assert env.http.get("/api/operator/audit", headers=op_h, params={"limit": 501}).status_code == 422
    assert env.http.get("/api/operator/audit", headers=op_h, params={"offset": -1}).status_code == 422
    assert env.http.get("/api/operator/audit", headers=op_h, params={"permit_id": -1}).status_code == 422
    assert env.http.get("/api/operator/audit", headers=op_h, params={"from_date": "2026-12-27", "to_date": "2026-12-20"}).status_code == 422
    assert env.http.get("/api/operator/permits/0/timeline", headers=op_h).status_code == 422
    assert env.http.get("/../../etc/passwd").status_code in (400, 404)


def test_report_rate_limit_and_csv_formula_injection_and_empty_pdf(env, monkeypatch):
    # Direct unit test for formula neutralization helper.
    for payload in ("=CMD|' /C calc'!A0", "+1+1", "-2+3", "@SUM(1+1)", "\t=1", "  =1+1"):
        assert reporting._csv_safe(payload).startswith("'")
    assert reporting._csv_safe(42) == 42

    with sqlite3.connect(env.store.path) as db:
        # Empty PDF renders safely without crashing.
        pdf = reporting.permits_pdf(db)
        assert pdf.startswith(b"%PDF-")

        # Formula-like actor string is neutralized in audit CSV export.
        db.execute(
            "INSERT INTO events(permit_id,actor,action,transcript,from_state,to_state,created_at) "
            "VALUES(NULL,?,?,?,?,?,?)",
            ("=HYPERLINK(\"http://evil.example\")", "note", "secret transcript", "IDLE", "IDLE",
             "2026-12-26T00:00:00+00:00"),
        )
        rows = list(csv.reader(io.StringIO(reporting.audit_csv(db))))
        actors = [r[2] for r in rows[1:]]
        assert any(a.startswith("'=HYPERLINK") for a in actors)
        assert "secret transcript" not in reporting.audit_csv(db)

    op_h = env.bearer("Demo Operator")
    monkeypatch.setenv("RATE_REPORTS_PER_MIN", "1")
    r1 = env.http.get("/api/operator/reports/permits.csv", headers=op_h)
    assert r1.status_code == 200
    assert r1.headers["content-disposition"] == "attachment; filename=lc-kavach-permits.csv"
    assert r1.headers["cache-control"] == "no-store"
    assert env.http.get("/api/operator/reports/permits.csv", headers=op_h).status_code == 429


# --- Browser Security Headers & Frontend Static Hygiene ---

def test_security_headers_and_frontend_hardening(env):
    home = env.http.get("/")
    assert home.status_code == 200
    assert home.headers["x-content-type-options"] == "nosniff"
    assert home.headers["x-frame-options"] == "DENY"
    assert home.headers["referrer-policy"] == "no-referrer"
    assert "microphone=(self)" in home.headers["permissions-policy"]
    assert "camera=()" in home.headers["permissions-policy"]
    assert "frame-ancestors 'none'" in home.headers["content-security-policy"]
    assert "object-src 'none'" in home.headers["content-security-policy"]
    assert home.headers["cache-control"] == "no-cache"

    api_res = env.http.get("/status", headers=env.bearer("Demo Lineman"))
    assert api_res.headers["cache-control"] == "no-store"

    from pathlib import Path
    root = Path(__file__).parent
    auth_js = (root / "static" / "auth.js").read_text(encoding="utf-8")
    operator_html = (root / "static" / "operator.html").read_text(encoding="utf-8")
    assert "sessionStorage.setItem(" not in auth_js
    assert "X-CSRF-Token" in auth_js
    assert "credentials:'same-origin'" in auth_js
    assert "prompt(" not in operator_html
    assert 'id="pin-reset-modal"' in operator_html
    assert 'onclick="loadTimeline(' not in operator_html


# --- Reliability & Error Handling ---

def test_voice_passes_timeout_and_sanitizes_stt_failure(env, monkeypatch):
    seen = {}

    def stt(**kwargs):
        seen["stt"] = kwargs
        raise TimeoutError("secret-key-abc timed out")

    monkeypatch.setenv("SARVAM_API_KEY", "secret-key-abc")
    monkeypatch.setenv("SARVAM_TIMEOUT_SECONDS", "9")
    monkeypatch.setattr(web, "client", lambda: NS(
        speech_to_text=NS(transcribe=stt),
        text_to_speech=NS(convert=lambda **k: NS(audios=["AAAA"])),
        chat=NS(completions_v2=lambda **k: reply(str(GOOD))),
    ))
    res = env.http.post("/voice", headers=env.bearer("Demo Lineman"),
                        files={"audio": ("a.wav", WAV, "audio/wav")})
    assert res.status_code == 502
    assert "secret-key-abc" not in res.text
    assert seen["stt"]["request_options"] == {"timeout_in_seconds": 9, "max_retries": 0}


def test_unexpected_error_returns_safe_json_500_without_traceback(env, monkeypatch):
    monkeypatch.setattr(env.store, "status", lambda: (_ for _ in ()).throw(RuntimeError("internal secret boom")))
    res = env.http.get("/status", headers=env.bearer("Demo Lineman"))
    assert res.status_code == 500
    assert "internal secret boom" not in res.text
    assert "Traceback" not in res.text


def test_rate_limiter_prunes_stale_keys(monkeypatch):
    limiter = security.RateLimiter(max_keys=5)
    t = [100.0]
    monkeypatch.setattr(security.time, "monotonic", lambda: t[0])
    for i in range(6):
        limiter.allow(("ip", i), 10)
    assert len(limiter.hits) <= 5
    t[0] = 200.0
    limiter.allow(("fresh", 1), 10)
    assert len(limiter.hits) <= 5
