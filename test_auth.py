import os
import sqlite3
import tempfile
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("LC_DB", os.path.join(tempfile.mkdtemp(), "import.db"))
import app as web  # noqa: E402
import auth  # noqa: E402

PINS = {"Demo Lineman": "111222", "Demo Operator": "333444", "Ramesh": "555666",
        "Suresh": "777888", "Mahesh": "999000"}
ASK = "feeder number two pole 5 ki LC kavali"


@pytest.fixture
def store(tmp_path, monkeypatch):
    s = auth.AuthStore(tmp_path / "a.db")
    for name, pin in PINS.items():
        s.set_pin(name, pin)
    monkeypatch.setattr(web, "store", s)
    return s


@pytest.fixture
def http(store):
    return TestClient(web.app)


def head(store, name):
    return {"Authorization": "Bearer " + store.login(name, PINS[name])["token"]}


def token(store, name):
    return store.login(name, PINS[name])["token"]


def rows(store, sql):
    db = sqlite3.connect(store.path)
    try:
        return db.execute(sql).fetchall()
    finally:
        db.close()


def last(store):
    return rows(store, "SELECT actor, actor_id, action FROM events ORDER BY id DESC LIMIT 1")[0]


def waiting(store):
    t = token(store, "Demo Lineman")
    store.voice_as(t, ASK)
    store.voice_as(t, "feeder 2 pole 5")
    return t


def returning(store):
    t = waiting(store)
    assert store.decide_as(token(store, "Demo Operator"), "approve")
    store.voice_as(t, "LC return")
    return t


def test_pins_and_tokens_are_not_stored_in_plaintext(store):
    t = token(store, "Ramesh")
    dump = str(rows(store, "SELECT * FROM users") + rows(store, "SELECT * FROM sessions")
               + rows(store, "SELECT * FROM events"))
    assert t not in dump and not any(pin in dump for pin in PINS.values())


def test_valid_login(store, http):
    res = http.post("/login", json={"name": "Ramesh", "pin": PINS["Ramesh"]})
    assert res.status_code == 200 and res.json()["role"] == "crew"
    assert last(store)[0] == "Ramesh" and last(store)[2] == "login_success"


def test_invalid_pin_and_lockout(store, http):
    for _ in range(5):
        assert http.post("/login", json={"name": "Ramesh", "pin": "000000"}).status_code == 401
    assert last(store)[2] == "login_failed"
    assert http.post("/login", json={"name": "Ramesh", "pin": PINS["Ramesh"]}).status_code == 429


def test_session_expiration(store, http, monkeypatch):
    h = head(store, "Demo Operator")
    later = auth.utcnow() + timedelta(minutes=16)
    monkeypatch.setattr(auth, "utcnow", lambda: later)
    assert http.get("/status", headers=h).status_code == 401
    assert last(store)[2] == "session_expired"


def test_logout_ends_session(store, http):
    h = head(store, "Ramesh")
    assert http.post("/logout", headers=h).status_code == 200
    assert http.get("/status", headers=h).status_code == 401


@pytest.mark.parametrize("method,url", [("get", "/status"), ("post", "/decide/approve"),
                                        ("post", "/clear"), ("post", "/logout"), ("post", "/voice")])
def test_unauthorized_api_access(store, http, method, url):
    files = {"files": {"audio": ("a.wav", b"0" * 4000)}} if url == "/voice" else {}
    assert getattr(http, method)(url, **files).status_code == 401
    assert last(store)[1:] == (None, "unauthenticated")


def test_unauthorized_operator_approval(store, http):
    waiting(store)
    res = http.post("/decide/approve", headers={"Authorization": "Bearer forged"},
                    json={"actor": "Demo Operator"})
    assert res.status_code == 401 and store.status()["state"] == "APPROVAL"


@pytest.mark.parametrize("name", ["Demo Lineman", "Ramesh"])
def test_non_operator_cannot_approve(store, http, name):
    waiting(store)
    res = http.post("/decide/approve", headers=head(store, name), json={"actor": "Demo Operator"})
    assert res.status_code == 403 and store.status()["state"] == "APPROVAL"
    assert last(store)[0] == name and last(store)[1] and last(store)[2] == "denied"


def test_operator_approval_records_user_id(store, http):
    waiting(store)
    assert http.post("/decide/approve", headers=head(store, "Demo Operator")).status_code == 200
    uid = rows(store, "SELECT id FROM users WHERE name='Demo Operator'")[0][0]
    assert last(store) == ("Demo Operator", uid, "approval")


def test_crew_cannot_confirm_another_member(store):
    returning(store)
    t = token(store, "Ramesh")
    for text in ["Suresh clear", "Ramesh Suresh clear"]:
        with pytest.raises(auth.AuthError) as e:
            store.voice_as(t, text)
        assert e.value.status == 403
    assert store.status()["cleared"] == [] and last(store)[2] == "denied"


def test_lineman_cannot_confirm_for_crew(store):
    t = returning(store)
    with pytest.raises(auth.AuthError):
        store.voice_as(t, "Ramesh clear")
    assert store.status()["cleared"] == []


@pytest.mark.parametrize("text", [ASK, "cancel"])
def test_crew_cannot_request_or_cancel(store, text):
    if text == "cancel":
        waiting(store)
    before = store.status()
    with pytest.raises(auth.AuthError):
        store.voice_as(token(store, "Ramesh"), text)
    assert store.status() == before


def test_crew_cannot_start_return(store):
    waiting(store)
    store.decide_as(token(store, "Demo Operator"), "approve")
    with pytest.raises(auth.AuthError):
        store.voice_as(token(store, "Ramesh"), "LC return")
    assert store.status()["state"] == "ACTIVE"


def test_duplicate_crew_confirmation(store, http):
    returning(store)
    h = head(store, "Ramesh")
    assert http.post("/clear", headers=h, json={"name": "Suresh"}).status_code == 200
    assert http.post("/clear", headers=h).status_code == 200
    assert store.status()["cleared"] == ["Ramesh"]
    assert last(store)[2] == "duplicate_confirmation"


def test_each_member_confirms_self(store):
    returning(store)
    store.voice_as(token(store, "Ramesh"), "Ramesh clear")
    store.clear_as(token(store, "Suresh"))
    assert store.status()["state"] == "RETURNING"
    store.voice_as(token(store, "Mahesh"), "మహేష్ clear")
    assert store.status()["state"] == "RETURNED"


def test_audit_failure_rolls_back(store):
    returning(store)
    crew, other = token(store, "Ramesh"), "Suresh"
    db = sqlite3.connect(store.path)
    db.execute("CREATE TRIGGER fail BEFORE INSERT ON events BEGIN SELECT RAISE(ABORT,'x'); END")
    db.commit()
    db.close()
    with pytest.raises(sqlite3.Error):
        store.clear_as(crew)
    assert store.status()["cleared"] == []
    sessions = len(rows(store, "SELECT * FROM sessions"))
    with pytest.raises(sqlite3.Error):
        store.login(other, PINS[other])
    assert len(rows(store, "SELECT * FROM sessions")) == sessions


def test_phase1_database_is_upgraded(tmp_path):
    from store import Store
    old = Store(tmp_path / "old.db")
    old.voice(ASK)
    new = auth.AuthStore(old.path)
    assert new.status()["state"] == "READBACK"
    assert len(rows(new, "SELECT * FROM events")) == 1
