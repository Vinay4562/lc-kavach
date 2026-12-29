"""Regression tests for Sarvam Dictate (8th product), teesukovacha policy queries, and stale banner clearing."""
from __future__ import annotations

import logging
import sqlite3
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient
from sarvamai.types import DictateVocabularyEntry

import app as web
import auth
import dictate_notes
import rules
from conftest import GOOD, WAV

ROOT = Path(__file__).parent
INDEX_HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
OPERATOR_HTML = (ROOT / "static" / "operator.html").read_text(encoding="utf-8")

PINS = {
    "Demo Lineman": "111222",
    "Demo Operator": "333444",
    "Ramesh": "555666",
    "Suresh": "777888",
    "Mahesh": "999000",
}
FAKE_WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 2400
FAKE_OGG = b"OggS" + b"\x00" * 2400
FAKE_MP4 = b"\x00\x00\x00\x18ftypisom" + b"\x00" * 2400
FAKE_MP3 = b"ID3\x03\x00\x00\x00\x00\x00\x00" + b"\x00" * 2400


class _FakeDictateClient:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []
        self.dictate = NS(transcribe=self._transcribe)

    def _transcribe(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return self.result


def _good_response(text="Checked Mango Feeder 2, Pole 5 earthing completed.", transcript="um checked mango feeder two pole five arthing completed", degraded=None):
    return NS(
        request_id="req_test_1",
        model="dictate-v1-2026-11-05",
        transcript=transcript,
        text=text,
        language_code="en-IN",
        corrections=[NS(heard="arthing", wrote="earthing", source="vocabulary")],
        degraded=degraded,
        usage=NS(audio_duration_s=3.2, words=9),
        output=None,
    )


@pytest.fixture
def env(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "dictate.db")
    for name, pin in PINS.items():
        store.set_pin(name, pin)
    monkeypatch.setattr(web, "store", store)
    monkeypatch.setattr(web, "limiter", web.RateLimiter())
    monkeypatch.delenv("LC_DICTATE_ENABLED", raising=False)
    monkeypatch.setenv("SARVAM_API_KEY", "test-secret-key-xyz")
    client = TestClient(web.app, raise_server_exceptions=False)

    def bearer(name):
        return {"Authorization": "Bearer " + store.login(name, PINS[name])["token"]}

    return NS(store=store, http=client, bearer=bearer, tmp_path=tmp_path)


def _last_event(store):
    with sqlite3.connect(store.path) as db:
        return db.execute(
            "SELECT action, transcript, from_state, to_state, detail FROM events ORDER BY id DESC LIMIT 1"
        ).fetchone()


# ---------------------------------------------------------------------------
# 1. Sarvam Dictate — vocabulary, validation, auth, flag, errors, privacy
# ---------------------------------------------------------------------------

def test_dictate_domain_vocabulary_is_valid_and_has_no_duplicate_sounds_like():
    vocab = dictate_notes.build_domain_vocabulary()
    words = {v["word"].lower() for v in vocab}
    for expected in ("lotus", "mango", "temple", "ramesh", "suresh", "mahesh", "lc", "earthing", "testing", "isolation", "feeder", "pole"):
        assert expected in words
    seen_sounds = {}
    for entry in vocab:
        DictateVocabularyEntry(**entry)  # SDK schema check
        for s in entry.get("sounds_like") or []:
            key = s.strip().lower()
            assert key not in seen_sounds, f"Duplicate sounds_like {s!r} for {seen_sounds[key]} and {entry['word']}"
            seen_sounds[key] = entry["word"]


def test_dictate_auth_matrix_blocks_unauthenticated_and_non_operators(env):
    assert env.http.get("/api/operator/dictate/config").status_code == 401
    assert env.http.post("/api/operator/dictate", files={"audio": ("n.wav", WAV, "audio/wav")}).status_code == 401
    assert env.http.get("/api/operator/dictate/notes").status_code == 401
    assert env.http.post("/api/operator/dictate/notes", json={"note_text": "hello"}).status_code == 401

    for role_user in ("Demo Lineman", "Ramesh"):
        hdr = env.bearer(role_user)
        assert env.http.get("/api/operator/dictate/config", headers=hdr).status_code == 403
        assert env.http.post("/api/operator/dictate", headers=hdr, files={"audio": ("n.wav", WAV, "audio/wav")}).status_code == 403
        assert env.http.get("/api/operator/dictate/notes", headers=hdr).status_code == 403
        assert env.http.post("/api/operator/dictate/notes", headers=hdr, json={"note_text": "hello"}).status_code == 403


def test_dictate_flag_off_disables_transcribe_without_calling_provider(env, monkeypatch):
    called = []
    monkeypatch.setattr(dictate_notes, "SarvamAI", lambda **_: called.append(1))
    op = env.bearer("Demo Operator")
    cfg = env.http.get("/api/operator/dictate/config", headers=op)
    assert cfg.status_code == 200
    assert cfg.json()["enabled"] is False
    assert "earthing" in cfg.json()["vocabulary_terms"]

    res = env.http.post(
        "/api/operator/dictate",
        headers=op,
        files={"audio": ("n.wav", WAV, "audio/wav")},
        data={"language_code": "en-IN", "mode": "codemix"},
    )
    assert res.status_code == 503
    assert "disabled" in res.json()["detail"].lower()
    assert not called


@pytest.mark.parametrize("filename,mime,payload,expected_status", [
    ("empty.wav", "audio/wav", b"", 400),
    ("tiny.wav", "audio/wav", b"RIFF" + b"\x00" * 100, 400),
    ("big.wav", "audio/wav", b"RIFF" + b"\x00" * 2_000_050, 413),
    ("fake.wav", "audio/wav", b"NOTAUDIO" * 400, 415),
    ("mismatch.wav", "audio/wav", FAKE_WEBM, 415),
    ("mismatch.webm", "audio/wav", FAKE_WEBM, 415),
    ("bad.exe", "audio/wav", WAV, 415),
    ("bad.wav", "text/plain", WAV, 415),
    ("tiny.txt", "text/plain", b"hello", 415),
    ("tiny_bad.exe", "application/octet-stream", b"MZ\x90\x00", 415),
])
def test_dictate_upload_validation(filename, mime, payload, expected_status):
    with pytest.raises(dictate_notes.DictateValidationError) as exc:
        dictate_notes.validate_audio_upload(payload, filename, mime, size_limit=2_000_000)
    assert exc.value.status == expected_status


@pytest.mark.parametrize("filename,mime,payload,expected_fmt", [
    ("clip.wav", "audio/wav", WAV, "wav"),
    ("clip.webm", "audio/webm", FAKE_WEBM, "webm"),
    ("clip.ogg", "audio/ogg", FAKE_OGG, "ogg"),
    ("clip.m4a", "audio/mp4", FAKE_MP4, "mp4"),
    ("clip.mp3", "audio/mpeg", FAKE_MP3, "mp3"),
])
def test_dictate_accepts_supported_magic_bytes_with_canonical_filename(filename, mime, payload, expected_fmt):
    meta = dictate_notes.validate_audio_upload(payload, filename, mime)
    assert meta["format"] == expected_fmt
    assert meta["canonical_filename"].startswith("note.")


def test_dictate_transcribe_success_privacy_and_state_unchanged(env, monkeypatch):
    monkeypatch.setenv("LC_DICTATE_ENABLED", "on")
    fake = _FakeDictateClient(result=_good_response())
    monkeypatch.setattr(dictate_notes, "SarvamAI", lambda **_: fake)

    # Create an APPROVAL permit first — Dictate must NEVER mutate permit state.
    lm = env.bearer("Demo Lineman")
    op = env.bearer("Demo Operator")
    env.store.voice_as(lm["Authorization"].split()[1], "feeder number 2 pole 5 ki LC kavali")
    env.store.voice_as(lm["Authorization"].split()[1], "feeder 2 pole 5")
    assert env.store.status()["state"] == "APPROVAL"

    before_files = set(env.tmp_path.iterdir())
    res = env.http.post(
        "/api/operator/dictate",
        headers=op,
        files={"audio": ("sensitive_operator_name.wav", WAV, "audio/wav")},
        data={"language_code": "auto", "mode": "codemix"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["model"] == "dictate-v1-2026-11-05"
    assert body["advisory_only"] is True
    assert body["audio_stored"] is False
    assert body["note_saved"] is False
    assert body["corrections"] == [{"heard": "arthing", "wrote": "earthing", "source": "vocabulary"}]
    assert "earthing completed" in body["text"]

    # Request sent to Sarvam uses canonical filename, no retries, domain vocabulary, and omits language_code on auto.
    assert len(fake.calls) == 1
    sent = fake.calls[0]
    assert sent["file"][0] == "note.wav"
    assert sent["mode"] == "codemix"
    assert "language_code" not in sent
    assert sent["request_options"]["max_retries"] == 0
    assert sent["style"]["preset"] == "clean"
    assert any(v["word"] == "earthing" for v in sent["vocabulary"])

    # No audio persisted to disk, permit state unchanged, audit logs metadata only (no transcript/note text).
    assert set(env.tmp_path.iterdir()) == before_files
    assert env.store.status()["state"] == "APPROVAL"
    ev = _last_event(env.store)
    assert ev[0] == "dictate_transcribed"
    assert ev[1] is None
    assert "content=not_stored" in (ev[4] or "")
    assert "audio=not_stored" in (ev[4] or "")
    assert "Mango" not in (ev[4] or "")
    assert "earthing" not in (ev[4] or "")


def test_dictate_append_only_saved_notes_and_audit_category_only(env):
    op = env.bearer("Demo Operator")
    secret_note = "Synthetic shift note: earthing rod checked on Mango #2 Pole 5."
    res = env.http.post(
        "/api/operator/dictate/notes",
        headers=op,
        json={"note_text": secret_note, "language_code": "en-IN", "source_model": "dictate-v1-2026-11-05"},
    )
    assert res.status_code == 201
    nid = res.json()["id"]
    assert res.json()["append_only"] is True

    # Audit event records category only — note body is NOT copied into events table.
    ev = _last_event(env.store)
    assert ev[0] == "dictate_note_saved"
    assert ev[1] is None
    assert "content=not_stored" in (ev[4] or "")
    assert "earthing rod" not in (ev[4] or "")

    listed = env.http.get("/api/operator/dictate/notes", headers=op)
    assert listed.status_code == 200
    assert listed.json()["items"][0]["id"] == nid
    assert listed.json()["items"][0]["note_text"] == secret_note

    # SQLite append-only triggers reject UPDATE and DELETE on operator_notes.
    with sqlite3.connect(env.store.path) as db:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("UPDATE operator_notes SET note_text='tampered' WHERE id=?", (nid,))
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            db.execute("DELETE FROM operator_notes WHERE id=?", (nid,))


def test_dictate_provider_errors_rate_limit_and_no_secret_leak(env, monkeypatch, caplog):
    monkeypatch.setenv("LC_DICTATE_ENABLED", "on")
    monkeypatch.setenv("RATE_DICTATE_PER_MIN", "2")
    op = env.bearer("Demo Operator")

    class _HttpErr(Exception):
        def __init__(self, status_code, msg):
            super().__init__(msg)
            self.status_code = status_code

    caplog.set_level(logging.ERROR, logger="lckavach")
    monkeypatch.setattr(dictate_notes, "SarvamAI", lambda **_: _FakeDictateClient(error=_HttpErr(402, "test-secret-key-xyz quota")))
    r1 = env.http.post("/api/operator/dictate", headers=op, files={"audio": ("n.wav", WAV, "audio/wav")})
    assert r1.status_code == 503 and "credits" in r1.json()["detail"].lower()

    monkeypatch.setattr(dictate_notes, "SarvamAI", lambda **_: _FakeDictateClient(error=TimeoutError("test-secret-key-xyz timeout")))
    r2 = env.http.post("/api/operator/dictate", headers=op, files={"audio": ("n.wav", WAV, "audio/wav")})
    assert r2.status_code == 504

    # 3rd call hits RATE_DICTATE_PER_MIN=2
    r3 = env.http.post("/api/operator/dictate", headers=op, files={"audio": ("n.wav", WAV, "audio/wav")})
    assert r3.status_code == 429

    assert "test-secret-key-xyz" not in caplog.text
    assert "QUOTA_EXHAUSTED" in caplog.text
    assert "TIMEOUT" in caplog.text


def test_dictate_missing_key_fails_closed(monkeypatch):
    monkeypatch.setenv("LC_DICTATE_ENABLED", "on")
    monkeypatch.delenv("SARVAM_API_KEY", raising=False)
    with pytest.raises(dictate_notes.DictateUnavailable) as exc:
        dictate_notes.transcribe_shift_note(WAV, "note.wav", "audio/wav")
    assert exc.value.code == "NOT_CONFIGURED"
    assert exc.value.status == 503


def test_dictate_operator_ui_wired_and_mobile_more_entry_present():
    for needle in (
        'data-panel="dictate-panel"',
        'id="dictate-panel"',
        'id="dictate-status"',
        'id="dictate-vocab"',
        'id="dictate-record-btn"',
        'id="dictate-transcribe-btn"',
        'id="dictate-draft"',
        'id="dictate-save-btn"',
        'id="dictate-discard-btn"',
        'id="dictate-notes-list"',
        "Sarvam Dictate advisory shift-log voice notes.",
        "'dictate-panel'",
        "loadDictateConfig()",
        "loadDictateNotes()",
        "dateText(n.created_at)",
    ):
        assert needle in OPERATOR_HTML, needle
    assert "fmtTime(" not in OPERATOR_HTML


# ---------------------------------------------------------------------------
# 2. TEESUKOVACHA / take-LC permission questions (all 3 languages & states)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("phrase", [
    "Ippudu nenu LC teesukovacha?",
    "Feeder 2 meeda LC teesukovacha?",
    "Feeder 2 meeda permit teesukovacha?",
    "LC teeskovaacha?",
    "ఇప్పుడు నేను LC తీసుకోవచ్చా?",
    "ఫీడర్ 2 మీద LC తీసుకోవచ్చా?",
    "abhi main LC le sakta hoon?",
    "feeder 2 par LC le sakte hain?",
    "क्या मैं अभी LC ले सकता हूँ?",
    "Can I take LC now?",
    "Can I take LC on Feeder 2?",
    "May I get LC now?",
])
def test_teesukovacha_and_take_lc_variants_classified_as_new_request_policy(phrase):
    assert rules.classify_status_query(phrase, "IDLE", list(rules.CREW)) == "new_request_policy"
    assert rules.classify_status_query(phrase, "ACTIVE", list(rules.CREW)) == "new_request_policy"
    assert rules.classify_status_query(phrase, "RETURNED", list(rules.CREW)) == "new_request_policy"


@pytest.mark.parametrize("state", ("IDLE", "READBACK", "APPROVAL", "ACTIVE", "RETURNING", "RETURNED"))
@pytest.mark.parametrize("lang,phrase", [
    ("te-IN", "Ippudu nenu LC teesukovacha?"),
    ("te-IN", "Feeder 2 meeda LC teesukovacha?"),
    ("hi-IN", "abhi main LC le sakta hoon?"),
    ("en-IN", "Can I take LC on Feeder 2?"),
])
def test_teesukovacha_answers_by_state_and_language_without_creating_permit(env, state, lang, phrase):
    lm = env.bearer("Demo Lineman")["Authorization"].split()[1]
    op = env.bearer("Demo Operator")["Authorization"].split()[1]
    if state != "IDLE":
        env.store.voice_as(lm, "feeder number 2 pole 5 ki LC kavali")
    if state in ("APPROVAL", "ACTIVE", "RETURNING", "RETURNED"):
        env.store.voice_as(lm, "feeder 2 pole 5")
    if state in ("ACTIVE", "RETURNING", "RETURNED"):
        assert env.store.decide_as(op, "approve") is True
    if state in ("RETURNING", "RETURNED"):
        env.store.voice_as(lm, "LC return")
    if state == "RETURNED":
        for name in ("Ramesh", "Suresh", "Mahesh"):
            env.store.clear_as(env.bearer(name)["Authorization"].split()[1])

    with sqlite3.connect(env.store.path) as db:
        permits_before = db.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    status_before = env.store.status()

    reply, after = env.store.voice_as(lm, phrase, language_code=lang)
    assert after == state
    assert env.store.status() == status_before
    with sqlite3.connect(env.store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM permits").fetchone()[0] == permits_before
    if state in ("IDLE", "RETURNED"):
        assert {"te-IN": "అవును సార్", "hi-IN": "हाँ सर", "en-IN": "Yes sir"}[lang] in reply
    elif state == "ACTIVE":
        assert "ACTIVE" in reply
    elif state == "RETURNING":
        assert "0/3" in reply
    else:
        assert state in reply
    ev = _last_event(env.store)
    assert ev[0] == "status_query" and ev[1] is None and "kind=new_request_policy" in (ev[4] or "")


@pytest.mark.parametrize("phrase", [
    "Feeder 2 meeda LC teesukovaddu",
    "LC తీసుకోవద్దు",
    "Ramesh clear ayyada?",
])
def test_teesukovacha_fix_preserves_negation_and_crew_question_blocks(phrase):
    assert rules.classify_status_query(phrase, "IDLE", list(rules.CREW)) is None
    assert rules.classify_status_query(phrase, "RETURNING", list(rules.CREW)) is None


def test_explicit_request_with_kavali_still_enters_readback(env):
    lm = env.bearer("Demo Lineman")["Authorization"].split()[1]
    _, after = env.store.voice_as(lm, "Feeder 2 pole 5 ki LC kavali", language_code="te-IN")
    assert after == "READBACK"


# ---------------------------------------------------------------------------
# 3. Clear stale blocked / mismatch banners when a new request starts
# ---------------------------------------------------------------------------

def test_field_ui_clears_stale_blocked_and_terminal_mismatch_banners():
    assert "function clearStaleBanners(" in INDEX_HTML
    assert "if(p&&['MISMATCH','REJECTED','CANCELLED'].includes(p.state))" in INDEX_HTML
    # Active/returning/readback/approval safety banners must NOT be in the stale-dismiss list.
    fn_start = INDEX_HTML.index("function clearStaleBanners(")
    fn_end = INDEX_HTML.index("function setBlockedBanner(")
    fn_body = INDEX_HTML[fn_start:fn_end]
    for persistent in ("ACTIVE", "RETURNING", "READBACK", "APPROVAL"):
        assert persistent not in fn_body
    # Called both on recording start and inside send() before processing the new voice turn.
    assert INDEX_HTML.count("clearStaleBanners({dismissTerminalStage:true});") >= 2
