import sqlite3

import pytest
from fastapi.testclient import TestClient

import app as web
import auth

PINS = {"Demo Lineman": "111222", "Demo Operator": "333444", "Ramesh": "555666",
        "Suresh": "777888", "Mahesh": "999000"}
ASK = "feeder number two pole 5 ki LC kavali"

@pytest.fixture
def store(tmp_path, monkeypatch):
    s = auth.AuthStore(tmp_path / "phase4.db")
    for name, pin in PINS.items():
        s.set_pin(name, pin)
    monkeypatch.setattr(web, "store", s)
    return s

@pytest.fixture
def http(store):
    return TestClient(web.app)

def login(store, name):
    return {"Authorization": "Bearer " + store.login(name, PINS[name])["token"]}

def count_events(store):
    with sqlite3.connect(store.path) as db:
        return db.execute("SELECT COUNT(*) FROM events").fetchone()[0]

def test_dashboard_requires_operator_role(store, http):
    assert http.get("/dashboard").status_code == 401
    assert http.get("/dashboard", headers=login(store, "Ramesh")).status_code == 403

def test_dashboard_is_read_only_and_returns_empty_state(store, http):
    headers = login(store, "Demo Operator")
    before = count_events(store)
    response = http.get("/dashboard", headers=headers)
    assert response.status_code == 200
    assert response.json()["permit"] is None
    assert response.json()["crew"] == []
    assert count_events(store) == before

def test_dashboard_shows_permit_crew_and_audit_without_transcripts(store, http):
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    store.voice_as(lineman, ASK)
    store.voice_as(lineman, "feeder 2 pole 5")
    headers = login(store, "Demo Operator")
    before = count_events(store)
    data = http.get("/dashboard", headers=headers).json()
    assert data["permit"]["state"] == "APPROVAL"
    assert data["permit"]["feeder_id"] == 2 and data["permit"]["section"] == 5
    assert len(data["crew"]) == 3 and all(not x["cleared"] for x in data["crew"])
    assert [x["action"] for x in data["audit"]] == ["login_success", "readback_ok", "request"]
    assert all("transcript" not in x for x in data["audit"])
    assert count_events(store) == before


def test_dashboard_shows_terminal_latest_permit(store, http):
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    operator = login(store, "Demo Operator")
    store.voice_as(lineman, ASK)
    store.voice_as(lineman, "feeder 2 pole 5")
    assert http.post("/decide/reject", headers=operator).status_code == 200
    data = http.get("/dashboard", headers=operator).json()
    assert data["permit"]["state"] == "REJECTED"
    assert data["audit"][0]["action"] == "rejection"


def test_complete_synthetic_permit_workflow_through_api_and_dashboard(store, http):
    """Exercise request/read-back, operator decision, crew return and audit visibility.
    Voice input is supplied as deterministic transcript text; this does not call Sarvam.
    """
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    operator = login(store, "Demo Operator")
    crew_tokens = {
        name: login(store, name)
        for name in ("Ramesh", "Suresh", "Mahesh")
    }

    # Request and exact read-back move the synthetic permit to operator approval.
    store.voice_as(lineman, ASK)
    store.voice_as(lineman, "feeder 2 pole 5")
    waiting = http.get("/dashboard", headers=operator).json()
    assert waiting["permit"]["state"] == "APPROVAL"
    assert waiting["permit"]["feeder_id"] == 2
    assert waiting["permit"]["section"] == 5
    assert len(waiting["crew"]) == 3
    assert http.post("/decide/approve", headers=operator).status_code == 200

    # Only after explicit operator approval can the return sequence begin.
    assert store.voice_as(lineman, "LC return")[1] == "RETURNING"
    for name in ("Ramesh", "Suresh", "Mahesh"):
        response = http.post("/clear", headers=crew_tokens[name])
        assert response.status_code == 200
        assert response.json()["confirmed"] is True
        assert http.get("/crew-status", headers=crew_tokens[name]).json()["confirmed"] is True

    completed = http.get("/dashboard", headers=operator).json()
    assert completed["permit"]["state"] == "RETURNED"
    assert len(completed["crew"]) == 3
    assert all(member["cleared"] for member in completed["crew"])
    actions = [event["action"] for event in completed["audit"]]
    assert "request" in actions
    assert "readback_ok" in actions
    assert "approval" in actions
    assert "return_requested" in actions
    assert actions.count("crew_confirmed") == 2
    assert "returned" in actions
    assert all("transcript" not in event for event in completed["audit"])


def test_crew_status_is_private_and_requires_crew_role(store, http):
    assert http.get("/crew-status").status_code == 401
    assert http.get("/crew-status", headers=login(store, "Demo Lineman")).status_code == 403
    assert http.get("/crew-status", headers=login(store, "Demo Operator")).status_code == 403
    response = http.get("/crew-status", headers=login(store, "Ramesh"))
    assert response.status_code == 200
    assert response.json() == {
        "permit_id": None, "state": "IDLE", "name": "Ramesh",
        "confirmation_required": False, "confirmed": False, "confirmed_at": None
    }


def test_crew_status_tracks_only_own_confirmation(store, http):
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    operator = login(store, "Demo Operator")
    ramesh = login(store, "Ramesh")
    suresh = login(store, "Suresh")
    store.voice_as(lineman, ASK)
    store.voice_as(lineman, "feeder 2 pole 5")
    assert http.post("/decide/approve", headers=operator).status_code == 200
    assert store.voice_as(lineman, "LC return")[1] == "RETURNING"

    before = http.get("/crew-status", headers=ramesh).json()
    assert before["confirmation_required"] is True
    assert before["confirmed"] is False
    assert before["name"] == "Ramesh"

    response = http.post("/clear", headers=ramesh)
    assert response.status_code == 200
    body = response.json()
    assert body["confirmed"] is True
    assert body["name"] == "Ramesh"
    assert body["state"] == "RETURNING"

    after_ramesh = http.get("/crew-status", headers=ramesh).json()
    after_suresh = http.get("/crew-status", headers=suresh).json()
    assert after_ramesh["confirmed"] is True
    assert after_suresh["confirmed"] is False
    assert after_suresh["confirmation_required"] is True

    # Repeated submission must not count as another crew member or complete the return.
    duplicate = http.post("/clear", headers=ramesh)
    assert duplicate.status_code == 200
    dashboard = http.get("/dashboard", headers=operator).json()
    assert dashboard["permit"]["state"] == "RETURNING"
    assert sum(x["cleared"] for x in dashboard["crew"]) == 1


def test_crew_voice_confirmation_records_only_authenticated_member(store):
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    operator = store.login("Demo Operator", PINS["Demo Operator"])["token"]
    ramesh = store.login("Ramesh", PINS["Ramesh"])["token"]
    suresh = store.login("Suresh", PINS["Suresh"])["token"]

    store.voice_as(lineman, ASK)
    store.voice_as(lineman, "feeder 2 pole 5")
    assert store.decide_as(operator, "approve") is True
    assert store.voice_as(lineman, "LC return")[1] == "RETURNING"

    # The spoken name must match the identity authenticated by the session.
    with pytest.raises(auth.AuthError) as denied:
        store.voice_as(suresh, "Ramesh clear")
    assert denied.value.status == 403

    reply, state = store.voice_as(ramesh, "Ramesh clear")
    assert state == "RETURNING"
    assert "Ramesh" in reply
    assert store.crew_status_as(ramesh)["confirmed"] is True
    assert store.crew_status_as(suresh)["confirmed"] is False


def test_crew_voice_confirmation_requires_own_name_and_clear(store):
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    operator = store.login("Demo Operator", PINS["Demo Operator"])["token"]
    ramesh = store.login("Ramesh", PINS["Ramesh"])["token"]

    store.voice_as(lineman, ASK)
    store.voice_as(lineman, "feeder 2 pole 5")
    store.decide_as(operator, "approve")
    store.voice_as(lineman, "LC return")

    # Missing the crew member's name cannot count as confirmation.
    store.voice_as(ramesh, "I am clear")
    assert store.crew_status_as(ramesh)["confirmed"] is False

    # A question or negated statement cannot count either.
    store.voice_as(ramesh, "Ramesh clear?")
    assert store.crew_status_as(ramesh)["confirmed"] is False
    store.voice_as(ramesh, "Ramesh not clear")
    assert store.crew_status_as(ramesh)["confirmed"] is False

    store.voice_as(ramesh, "Ramesh clear")
    assert store.crew_status_as(ramesh)["confirmed"] is True
