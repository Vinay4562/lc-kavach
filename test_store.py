import os
import sqlite3
import tempfile
from datetime import timedelta, datetime
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

from conftest import FAKE_EXTRACTION, WAV

os.environ["LC_DB"] = os.path.join(tempfile.mkdtemp(), "import.db")
import app as web  # noqa: E402
from auth import AuthStore  # noqa: E402
from store import Store  # noqa: E402

ASK = "feeder number two pole 5 ki LC kavali"


def rows(store, sql):
    db = sqlite3.connect(store.path)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


def actions(store):
    return [a for (a,) in rows(store, "SELECT action FROM events ORDER BY id")]


def break_audit(store):
    db = sqlite3.connect(store.path)
    db.execute("CREATE TRIGGER fail BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'disk full'); END")
    db.commit()
    db.close()


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "t.db")


def returning(store):
    store.voice(ASK)
    store.voice("feeder 2 pole 5")
    assert store.decide("approve")
    store.voice("LC return")


def test_state_and_crew_survive_restart(store):
    returning(store)
    store.voice("Ramesh clear")
    again = Store(store.path)
    assert again.status() == {"state": "RETURNING", "feeder": 2, "section": 5, "cleared": ["Ramesh"]}
    again.voice("Suresh clear")
    again.voice("Mahesh clear")
    assert Store(store.path).status()["state"] == "RETURNED"


def test_duplicate_confirmation_counts_once(store):
    returning(store)
    store.voice("Ramesh clear")
    first = rows(store, "SELECT cleared_at FROM permit_crew WHERE cleared_at IS NOT NULL")
    store.voice("Ramesh clear")
    assert store.status()["cleared"] == ["Ramesh"]
    assert rows(store, "SELECT cleared_at FROM permit_crew WHERE cleared_at IS NOT NULL") == first
    assert actions(store)[-1] == "duplicate_confirmation"


def test_full_audit_trail_in_utc(store):
    returning(store)
    for line in ["Mahesh clear?", "Ramesh clear", "Suresh clear", "Mahesh clear"]:
        store.voice(line)
    assert actions(store) == ["request", "readback_ok", "approval", "return_requested", "blocked",
                              "crew_confirmed", "crew_confirmed", "returned"]
    for (stamp,) in rows(store, "SELECT created_at FROM events"):
        assert datetime.fromisoformat(stamp).utcoffset() == timedelta(0)


def test_mismatch_rejection_cancel_and_blocked_are_kept(store):
    store.voice(ASK)
    store.voice("feeder 3 pole 5")
    store.voice(ASK)
    store.voice("feeder 2 pole 5")
    assert store.decide("reject")
    assert not store.decide("approve")
    store.voice(ASK)
    store.voice("cancel")
    assert actions(store) == ["request", "mismatch", "request", "readback_ok", "rejection",
                              "blocked_decision", "request", "cancelled"]
    assert [s for (s,) in rows(store, "SELECT state FROM permits ORDER BY id")] == [
        "MISMATCH", "REJECTED", "CANCELLED"]


def test_new_request_after_return_keeps_history(store):
    returning(store)
    for name in ["Ramesh", "Suresh", "Mahesh"]:
        store.voice(f"{name} clear")
    store.voice(ASK)
    assert [s for (s,) in rows(store, "SELECT state FROM permits ORDER BY id")] == ["RETURNED", "READBACK"]


@pytest.mark.parametrize("sql", ["UPDATE events SET action='x'", "DELETE FROM events",
                                 "INSERT OR REPLACE INTO events SELECT * FROM events"])
def test_audit_log_is_append_only(store, sql):
    store.voice(ASK)
    db = store._connect()
    with pytest.raises(sqlite3.IntegrityError):
        db.execute(sql)
    db.close()


def test_failed_audit_write_blocks_new_request(store):
    break_audit(store)
    with pytest.raises(sqlite3.Error):
        store.voice(ASK)
    assert store.status() == {"state": "IDLE"}
    assert rows(store, "SELECT * FROM permits") == []


def test_failed_audit_write_blocks_approval(store):
    store.voice(ASK)
    store.voice("feeder 2 pole 5")
    break_audit(store)
    with pytest.raises(sqlite3.Error):
        store.decide("approve")
    assert store.status()["state"] == "APPROVAL"


def test_failed_audit_write_blocks_crew_confirmation(store):
    returning(store)
    break_audit(store)
    with pytest.raises(sqlite3.Error):
        store.voice("Ramesh clear")
    assert store.status()["cleared"] == []


def test_api_uses_database_and_fails_closed(store, monkeypatch):
    def tts_down(**kwargs):
        raise RuntimeError("down")
    fake = NS(speech_to_text=NS(transcribe=lambda **k: NS(transcript=ASK)),
              text_to_speech=NS(convert=tts_down), chat=FAKE_EXTRACTION)
    store = AuthStore(store.path)
    store.set_pin("Demo Lineman", "482913")
    monkeypatch.setattr(web, "store", store)
    monkeypatch.setattr(web, "client", lambda: fake)
    http = TestClient(web.app)
    token = store.login("Demo Lineman", "482913")["token"]
    http.headers["Authorization"] = f"Bearer {token}"
    post = lambda: http.post("/voice", files={"audio": ("a.wav", WAV, "audio/wav")})
    res = post()
    assert res.status_code == 200 and res.json()["audio"] is None
    assert http.get("/status").json()["state"] == "READBACK"
    break_audit(store)
    assert post().status_code == 503
    assert http.get("/status").json()["state"] == "READBACK"
