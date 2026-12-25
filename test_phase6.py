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


@pytest.fixture
def setup(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "phase6.db")
    for name, pin in PINS.items():
        store.set_pin(name, pin)
    monkeypatch.setattr(web, "store", store)
    http = TestClient(web.app)
    def headers(name):
        return {"Authorization": "Bearer " + store.login(name, PINS[name])["token"]}
    return store, http, headers


def test_operator_can_list_accounts_without_credentials(setup):
    store, http, headers = setup
    response = http.get("/api/operator/users", headers=headers("Demo Operator"))
    assert response.status_code == 200
    items = response.json()["items"]
    assert {item["name"] for item in items} == set(PINS)
    assert all(set(item) == {"id", "name", "role", "active"} for item in items)
    assert all(item["active"] is True for item in items)


@pytest.mark.parametrize("name", ["Demo Lineman", "Ramesh"])
def test_non_operator_cannot_manage_accounts(setup, name):
    store, http, headers = setup
    assert http.get("/api/operator/users", headers=headers(name)).status_code == 403
    assert http.post("/api/operator/users/3/deactivate", headers=headers(name)).status_code == 403
    assert http.post("/api/operator/users/3/pin", headers=headers(name), json={"pin": "123456"}).status_code == 403


def test_deactivation_invalidates_existing_session_and_blocks_login(setup):
    store, http, headers = setup
    crew_token = store.login("Ramesh", PINS["Ramesh"])["token"]
    crew_id = store.accounts_as(store.login("Demo Operator", PINS["Demo Operator"])["token"])["items"]
    crew_id = next(x["id"] for x in crew_id if x["name"] == "Ramesh")
    response = http.post(f"/api/operator/users/{crew_id}/deactivate",
                         headers=headers("Demo Operator"))
    assert response.status_code == 200 and response.json()["active"] is False
    assert http.get("/status", headers={"Authorization": "Bearer " + crew_token}).status_code == 401
    assert http.post("/login", json={"name": "Ramesh", "pin": PINS["Ramesh"]}).status_code == 401
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT active FROM users WHERE id=?", (crew_id,)).fetchone()[0] == 0
        assert db.execute("SELECT COUNT(*) FROM sessions WHERE user_id=?", (crew_id,)).fetchone()[0] == 0


def test_last_active_operator_cannot_be_deactivated(setup):
    store, http, headers = setup
    operator_id = next(x["id"] for x in store.accounts_as(
        store.login("Demo Operator", PINS["Demo Operator"])["token"])["items"]
        if x["name"] == "Demo Operator")
    response = http.post(f"/api/operator/users/{operator_id}/deactivate",
                         headers=headers("Demo Operator"))
    assert response.status_code == 409
    assert store.login("Demo Operator", PINS["Demo Operator"])["role"] == "operator"


def test_account_assigned_to_live_permit_cannot_be_deactivated(setup):
    store, http, headers = setup
    lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    store.voice_as(lineman, "feeder number two pole 5 ki LC kavali")
    crew_id = next(x["id"] for x in store.accounts_as(
        store.login("Demo Operator", PINS["Demo Operator"])["token"])["items"]
        if x["name"] == "Ramesh")
    response = http.post(f"/api/operator/users/{crew_id}/deactivate",
                         headers=headers("Demo Operator"))
    assert response.status_code == 409


def test_pin_reset_invalidates_sessions_and_clears_lockout(setup):
    store, http, headers = setup
    old_token = store.login("Ramesh", PINS["Ramesh"])["token"]
    crew_id = next(x["id"] for x in store.accounts_as(
        store.login("Demo Operator", PINS["Demo Operator"])["token"])["items"]
        if x["name"] == "Ramesh")
    response = http.post(f"/api/operator/users/{crew_id}/pin",
                         headers=headers("Demo Operator"), json={"pin": "246810"})
    assert response.status_code == 200
    assert response.json()["sessions_invalidated"] is True
    assert http.get("/status", headers={"Authorization": "Bearer " + old_token}).status_code == 401
    assert http.post("/login", json={"name": "Ramesh", "pin": PINS["Ramesh"]}).status_code == 401
    assert http.post("/login", json={"name": "Ramesh", "pin": "246810"}).status_code == 200


def test_account_admin_actions_are_audited(setup):
    store, http, headers = setup
    crew_id = next(x["id"] for x in store.accounts_as(
        store.login("Demo Operator", PINS["Demo Operator"])["token"])["items"]
        if x["name"] == "Ramesh")
    assert http.post(f"/api/operator/users/{crew_id}/pin",
                     headers=headers("Demo Operator"), json={"pin": "246810"}).status_code == 200
    with sqlite3.connect(store.path) as db:
        row = db.execute(
            "SELECT actor, action, actor_id FROM events WHERE action='account_pin_reset' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    assert row[0] == "Demo Operator" and row[1] == "account_pin_reset" and row[2] is not None



@pytest.mark.parametrize(
    ("account_name", "expected_action", "expected_reason"),
    [
        ("Demo Operator", "account_deactivation_blocked_last_operator", "last_active_operator"),
        ("Ramesh", "account_deactivation_blocked_active_permit", "active_permit_assignment"),
    ],
)
def test_blocked_deactivation_attempts_are_audited(setup, account_name, expected_action, expected_reason):
    store, http, headers = setup
    if account_name == "Ramesh":
        lineman = store.login("Demo Lineman", PINS["Demo Lineman"])["token"]
        store.voice_as(lineman, "feeder number two pole 5 ki LC kavali")
    accounts = store.accounts_as(store.login("Demo Operator", PINS["Demo Operator"])["token"])["items"]
    target = next(x for x in accounts if x["name"] == account_name)
    response = http.post(f"/api/operator/users/{target['id']}/deactivate",
                         headers=headers("Demo Operator"))
    assert response.status_code == 409
    with sqlite3.connect(store.path) as db:
        row = db.execute(
            "SELECT actor, action, actor_id, detail FROM events WHERE action=? ORDER BY id DESC LIMIT 1",
            (expected_action,),
        ).fetchone()
        active = db.execute("SELECT active FROM users WHERE id=?", (target["id"],)).fetchone()[0]
    assert row is not None
    assert row[0] == "Demo Operator" and row[1] == expected_action and row[2] is not None
    assert f"target_account_id={target['id']}" in row[3]
    assert f"target_account={account_name}" in row[3]
    assert f"reason={expected_reason}" in row[3]
    assert active == 1


def test_invalid_pin_and_unknown_account_are_rejected(setup):
    store, http, headers = setup
    assert http.post("/api/operator/users/999/pin",
                     headers=headers("Demo Operator"), json={"pin": "123"}).status_code == 422
    assert http.post("/api/operator/users/999/pin",
                     headers=headers("Demo Operator"), json={"pin": "123456"}).status_code == 404
