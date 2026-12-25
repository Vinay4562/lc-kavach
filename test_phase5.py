import sqlite3

import pytest
from fastapi.testclient import TestClient

import app as web
import auth

PINS = {
    "Demo Lineman": "111222",
    "Demo Operator": "333444",
    "Ramesh": "555666",
    "Suresh": "777888",
    "Mahesh": "999000",
}
ASK = "feeder number two pole 5 ki LC kavali"


@pytest.fixture
def setup(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "notifications.db")
    for name, pin in PINS.items():
        store.set_pin(name, pin)
    monkeypatch.setattr(web, "store", store)
    http = TestClient(web.app)
    def headers(name):
        token = store.login(name, PINS[name])["token"]
        return {"Authorization": "Bearer " + token}
    return store, http, headers


def notifications(store, name):
    with sqlite3.connect(store.path) as db:
        uid = db.execute("SELECT id FROM users WHERE name=?", (name,)).fetchone()[0]
        return db.execute(
            "SELECT permit_id, kind, title, message, read_at FROM notifications "
            "WHERE user_id=? ORDER BY id", (uid,)
        ).fetchall()


def start_request(store, headers):
    store.voice_as(store.login("Demo Lineman", PINS["Demo Lineman"])["token"], ASK)
    store.voice_as(store.login("Demo Lineman", PINS["Demo Lineman"])["token"], "feeder 2 pole 5")


def test_new_request_notifies_operator_only(setup):
    store, http, headers = setup
    start_request(store, headers)
    operator = http.get("/api/notifications", headers=headers("Demo Operator"))
    holder = http.get("/api/notifications", headers=headers("Demo Lineman"))
    crew = http.get("/api/notifications", headers=headers("Ramesh"))
    assert operator.status_code == 200
    assert operator.json()["unread_count"] == 1
    assert operator.json()["items"][0]["kind"] == "permit_request"
    assert operator.json()["items"][0]["permit_id"] == 1
    assert holder.json() == {"items": [], "unread_count": 0}
    assert crew.json() == {"items": [], "unread_count": 0}


def test_approval_and_return_request_notify_intended_recipients(setup):
    store, http, headers = setup
    start_request(store, headers)
    assert store.decide_as(store.login("Demo Operator", PINS["Demo Operator"])["token"], "approve")
    holder = http.get("/api/notifications", headers=headers("Demo Lineman")).json()
    crew = http.get("/api/notifications", headers=headers("Ramesh")).json()
    assert [n["kind"] for n in holder["items"]] == ["permit_approved"]
    assert [n["kind"] for n in crew["items"]] == ["permit_approved"]

    store.voice_as(store.login("Demo Lineman", PINS["Demo Lineman"])["token"], "LC return")
    for name in ("Ramesh", "Suresh", "Mahesh"):
        body = http.get("/api/notifications", headers=headers(name)).json()
        assert body["items"][0]["kind"] == "crew_confirmation_required"
        assert body["items"][0]["permit_id"] == 1


def test_notifications_are_private_and_read_state_is_per_user(setup):
    store, http, headers = setup
    start_request(store, headers)
    operator_headers = headers("Demo Operator")
    holder_headers = headers("Demo Lineman")
    notification_id = http.get("/api/notifications", headers=operator_headers).json()["items"][0]["id"]

    # A different authenticated account cannot read or mutate another user's notification.
    denied = http.post(f"/api/notifications/{notification_id}/read", headers=holder_headers)
    assert denied.status_code == 404
    assert http.get("/api/notifications", headers=holder_headers).json()["items"] == []

    marked = http.post(f"/api/notifications/{notification_id}/read", headers=operator_headers)
    assert marked.status_code == 200
    again = http.post(f"/api/notifications/{notification_id}/read", headers=operator_headers)
    assert again.status_code == 200
    data = http.get("/api/notifications", headers=operator_headers).json()
    assert data["unread_count"] == 0
    assert data["items"][0]["read_at"] is not None


def test_notification_endpoints_require_authenticated_session(setup):
    store, http, headers = setup
    assert http.get("/api/notifications").status_code == 401
    assert http.post("/api/notifications/1/read").status_code == 401


def test_notification_creation_rolls_back_with_workflow_transaction(setup):
    store, http, headers = setup
    with sqlite3.connect(store.path) as db:
        db.execute("""
            CREATE TRIGGER fail_notification BEFORE INSERT ON notifications
            BEGIN SELECT RAISE(ABORT, 'synthetic notification storage failure'); END
        """)
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    with pytest.raises(sqlite3.IntegrityError):
        store.voice_as(lineman, ASK)
    assert store.status() == {"state": "IDLE"}
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM permits").fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == 0


def test_return_completion_notifies_holder_and_operator(setup):
    store, http, headers = setup
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    operator = store.login("Demo Operator", PINS["Demo Operator"])["token"]
    start_request(store, headers)
    assert store.decide_as(operator, "approve")
    store.voice_as(lineman, "LC return")
    for name in ("Ramesh", "Suresh", "Mahesh"):
        store.clear_as(store.login(name, PINS[name])["token"])

    holder_kinds = [n[1] for n in notifications(store, "Demo Lineman")]
    operator_kinds = [n[1] for n in notifications(store, "Demo Operator")]
    assert "permit_returned" in holder_kinds
    assert "permit_returned" in operator_kinds
