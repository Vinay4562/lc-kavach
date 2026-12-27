"""Tests for field confirmation & feeder status visibility across all workflow stages."""
from pathlib import Path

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
def env(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "field.db")
    for name, pin in PINS.items():
        store.set_pin(name, pin)
    monkeypatch.setattr(web, "store", store)
    http = TestClient(web.app)

    def tok(name):
        return store.login(name, PINS[name])["token"]

    def h(name):
        return {"Authorization": "Bearer " + tok(name)}

    return store, http, tok, h


def test_field_overview_requires_auth(env):
    _, http, _, _ = env
    assert http.get("/api/field/overview").status_code == 401


def test_field_overview_idle_state_shows_all_feeders(env):
    _, http, _, h = env
    res = http.get("/api/field/overview", headers=h("Demo Lineman"))
    assert res.status_code == 200
    body = res.json()
    assert body["latest_permit"] is None
    assert body["scope"] == "SYNTHETIC_DEMO_ONLY"
    assert body["electrical_safety_assessment"] is False
    feeders = body["feeders"]
    assert len(feeders) == 3
    assert [f["feeder_name"] for f in feeders] == ["lotus", "mango", "temple"]
    assert all(f["current_state"] == "IDLE" and f["status_label"] == "No permit" for f in feeders)
    assert all(f["charge_safety"] == "NOT_ASSESSED_BY_THIS_PROTOTYPE" for f in feeders)


def test_field_overview_full_lifecycle_and_crew_privacy(env):
    store, http, tok, h = env
    lm = tok("Demo Lineman")
    op = tok("Demo Operator")
    ramesh = tok("Ramesh")
    suresh = tok("Suresh")
    mahesh = tok("Mahesh")

    # A. Request submitted -> READBACK
    store.voice_as(lm, ASK)
    ov = http.get("/api/field/overview", headers=h("Demo Lineman")).json()
    p = ov["latest_permit"]
    assert p["state"] == "READBACK"
    assert p["status_label"] == "Awaiting read-back"
    assert p["feeder_id"] == 2 and p["feeder_name"] == "mango" and p["section"] == 5
    assert p["holder"] == "Demo Lineman"

    # B. Read-back confirmed -> APPROVAL
    store.voice_as(lm, "feeder 2 pole 5")
    ov_lm = http.get("/api/field/overview", headers=h("Demo Lineman")).json()
    ov_cr = http.get("/api/field/overview", headers=h("Ramesh")).json()
    assert ov_lm["latest_permit"]["state"] == "APPROVAL"
    assert ov_lm["latest_permit"]["readback_confirmed_at"] is not None
    assert ov_cr["latest_permit"]["state"] == "APPROVAL"
    assert ov_cr["latest_permit"]["status_label"] == "Pending approval"
    assert ov_cr["latest_permit"]["crew"] == []  # privacy enforced

    # C. Operator approval -> ACTIVE with approver + timestamp
    assert store.decide_as(op, "approve") is True
    ov_lm = http.get("/api/field/overview", headers=h("Demo Lineman")).json()
    ov_cr = http.get("/api/field/overview", headers=h("Ramesh")).json()
    assert ov_lm["latest_permit"]["state"] == "ACTIVE"
    assert ov_lm["latest_permit"]["approved_by"] == "Demo Operator"
    assert ov_lm["latest_permit"]["approved_at"] is not None
    assert ov_cr["latest_permit"]["approved_by"] == "Demo Operator"
    assert ov_cr["latest_permit"]["approved_at"] is not None
    mango = next(f for f in ov_cr["feeders"] if f["feeder_id"] == 2)
    assert mango["current_state"] == "ACTIVE" and mango["status_label"] == "LC Active"
    assert mango["section"] == 5

    # E. Return requested -> RETURNING
    store.voice_as(lm, "LC return")
    ov_lm = http.get("/api/field/overview", headers=h("Demo Lineman")).json()
    ov_cr = http.get("/api/field/overview", headers=h("Ramesh")).json()
    assert ov_lm["latest_permit"]["state"] == "RETURNING"
    assert ov_lm["latest_permit"]["return_requested_at"] is not None
    assert ov_lm["latest_permit"]["crew_confirmed"] == 0
    assert ov_lm["latest_permit"]["crew_total"] == 3
    assert len(ov_lm["latest_permit"]["crew"]) == 3
    assert ov_cr["latest_permit"]["crew"] == []
    assert ov_cr["latest_permit"]["own_confirmation"]["confirmation_required"] is True
    assert ov_cr["latest_permit"]["own_confirmation"]["confirmed"] is False

    # F. Crew confirmation progress (Ramesh confirms; Suresh does NOT see Ramesh's name/timestamp)
    store.clear_as(ramesh)
    ov_lm = http.get("/api/field/overview", headers=h("Demo Lineman")).json()
    ov_r = http.get("/api/field/overview", headers=h("Ramesh")).json()
    ov_s = http.get("/api/field/overview", headers=h("Suresh")).json()
    assert ov_lm["latest_permit"]["crew_confirmed"] == 1
    assert any(c["name"] == "Ramesh" and c["confirmed"] and c["confirmed_at"] for c in ov_lm["latest_permit"]["crew"])
    assert any(c["name"] == "Suresh" and not c["confirmed"] and c["confirmed_at"] is None for c in ov_lm["latest_permit"]["crew"])
    assert ov_r["latest_permit"]["own_confirmation"]["confirmed"] is True
    assert ov_r["latest_permit"]["own_confirmation"]["confirmed_at"] is not None
    assert ov_r["latest_permit"]["crew_confirmed"] == 1
    assert ov_r["latest_permit"]["crew"] == []
    assert ov_s["latest_permit"]["own_confirmation"]["confirmed"] is False
    assert ov_s["latest_permit"]["crew_confirmed"] == 1
    assert ov_s["latest_permit"]["crew"] == []
    assert "Ramesh" not in str(ov_s["latest_permit"])

    # G. Final return -> RETURNED
    store.clear_as(suresh)
    store.clear_as(mahesh)
    ov_lm = http.get("/api/field/overview", headers=h("Demo Lineman")).json()
    assert ov_lm["latest_permit"]["state"] == "RETURNED"
    assert ov_lm["latest_permit"]["crew_confirmed"] == 3
    assert ov_lm["latest_permit"]["returned_at"] is not None
    mango = next(f for f in ov_lm["feeders"] if f["feeder_id"] == 2)
    assert mango["current_state"] == "RETURNED" and mango["status_label"] == "Returned"


def test_field_overview_preserves_rejected_and_mismatch_states(env):
    store, http, tok, h = env
    lm = tok("Demo Lineman")
    op = tok("Demo Operator")

    # D. Operator rejection remains visible (even though /status returns IDLE for compatibility).
    store.voice_as(lm, ASK)
    store.voice_as(lm, "feeder 2 pole 5")
    assert store.decide_as(op, "reject") is True
    assert store.status() == {"state": "IDLE"}
    ov_lm = http.get("/api/field/overview", headers=h("Demo Lineman")).json()
    ov_cr = http.get("/api/field/overview", headers=h("Ramesh")).json()
    assert ov_lm["latest_permit"]["state"] == "REJECTED"
    assert ov_lm["latest_permit"]["rejected_by"] == "Demo Operator"
    assert ov_lm["latest_permit"]["rejected_at"] is not None
    assert ov_cr["latest_permit"]["state"] == "REJECTED"
    assert ov_cr["latest_permit"]["status_label"] == "Rejected"

    # H. Read-back mismatch remains visible in /api/field/overview.
    store.voice_as(lm, ASK)
    store.voice_as(lm, "feeder 1 pole 9")
    assert store.status() == {"state": "IDLE"}
    ov_mm = http.get("/api/field/overview", headers=h("Demo Lineman")).json()
    assert ov_mm["latest_permit"]["state"] == "MISMATCH"
    assert ov_mm["latest_permit"]["status_label"] == "Mismatch"


def test_field_overview_is_read_only(env):
    store, http, tok, h = env
    store.voice_as(tok("Demo Lineman"), ASK)
    headers = h("Demo Lineman")
    db = store._connect()
    try:
        before_events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        db.close()
    res = http.get("/api/field/overview", headers=headers)
    assert res.status_code == 200
    db = store._connect()
    try:
        after_events = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        db.close()
    assert before_events == after_events


def test_index_html_has_required_stage_confirmations_and_feeder_board():
    html = (Path(__file__).parent / "static" / "index.html").read_text(encoding="utf-8")
    for needle in (
        'id="stage-banner"',
        'id="blocked-banner"',
        'id="feeder-board-wrap"',
        "/api/field/overview",
        "LC Request Received",
        "Read-back Confirmed",
        "Line Clearance Approved",
        "Workflow approval recorded. Follow official LC procedure, testing and earthing before work.",
        "Line Clearance Rejected",
        "LC Return Requested",
        "Confirm you are off the line",
        "Line Clearance Returned",
        "Official restoration procedure still applies independently.",
        "Asia/Kolkata",
        "POLL_MS=3000",
    ):
        assert needle in html
    assert "sessionStorage.setItem(" not in html
