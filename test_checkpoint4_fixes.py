"""Regression tests for Checkpoint 4 swap feedback fixes (Manikanta_Boda, Prabhav)."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as web
import auth
import demo_config
import personality
import rules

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


def _seed(db_path):
    s = auth.AuthStore(db_path)
    for name, pin in PINS.items():
        s.set_pin(name, pin)
    return s


# ---------------------------------------------------------------------------
# 1. Persistence, restart survival, storage status & flag-gated demo reset
# ---------------------------------------------------------------------------

def test_returning_permit_alerts_and_audit_survive_restart_and_demo_pin_sync(tmp_path):
    db_path = tmp_path / "nested" / "sub" / "lc_kavach.db"
    s1 = _seed(db_path)
    assert db_path.exists()
    lm = s1.login("Demo Lineman", PINS["Demo Lineman"])["token"]
    op = s1.login("Demo Operator", PINS["Demo Operator"])["token"]

    # Create Permit #1 (returned) and Permit #2 (RETURNING 0/3)
    s1.voice_as(lm, "feeder number 1 pole 2 ki LC kavali")
    s1.voice_as(lm, "feeder 1 pole 2")
    assert s1.decide_as(op, "approve") is True
    s1.voice_as(lm, "LC return")
    for crew_name in ("Ramesh", "Suresh", "Mahesh"):
        s1.clear_as(s1.login(crew_name, PINS[crew_name])["token"])

    s1.voice_as(lm, "feeder number 2 pole 5 ki LC kavali")
    s1.voice_as(lm, "feeder 2 pole 5")
    assert s1.decide_as(op, "approve") is True
    s1.voice_as(lm, "LC return")

    init_before = s1.storage_status()["initialized_at"]
    boots_before = s1.storage_status()["boot_count"]
    with sqlite3.connect(db_path) as db:
        events_before = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        notifs_before = db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0]
    assert notifs_before > 0

    # Simulate full server restart + LC_SHOW_DEMO_PINS=on pin sync on same DB path.
    s2 = auth.AuthStore(db_path)
    s2.sync_demo_pins(demo_config.configured_demo_pins())
    st2 = s2.storage_status()
    assert st2["initialized_at"] == init_before
    assert st2["boot_count"] == boots_before + 1

    # Fresh sign-in must still see Permit #2 RETURNING 0/3, Feeder #2, alerts, and audit.
    lm2 = s2.login("Demo Lineman", demo_config.configured_demo_pins()["Demo Lineman"])["token"]
    ov = s2.field_overview_as(lm2)
    assert ov["latest_permit"]["id"] == 2
    assert ov["latest_permit"]["state"] == "RETURNING"
    assert ov["latest_permit"]["crew_confirmed"] == 0
    assert ov["latest_permit"]["crew_total"] == 3
    f2 = next(f for f in ov["feeders"] if f["feeder_id"] == 2)
    assert f2["permit_id"] == 2 and f2["current_state"] == "RETURNING"
    assert ov["storage"]["initialized_at"] == init_before
    with sqlite3.connect(db_path) as db:
        assert db.execute("SELECT COUNT(*) FROM events").fetchone()[0] >= events_before
        assert db.execute("SELECT COUNT(*) FROM notifications").fetchone()[0] == notifs_before


def test_storage_status_detects_ephemeral_render_and_hides_paths(tmp_path, monkeypatch):
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("LC_PERSISTENT_DB", raising=False)
    s = _seed(tmp_path / "ephemeral.db")
    st = s.storage_status()
    assert st["mode"] == "ephemeral_cloud"
    assert st["ephemeral"] is True
    assert "temporary" in (st["warning"] or "").lower()
    assert str(tmp_path) not in str(st)

    monkeypatch.setenv("LC_PERSISTENT_DB", "on")
    st_p = s.storage_status()
    assert st_p["mode"] == "persistent"
    assert st_p["ephemeral"] is False
    assert st_p["warning"] is None


def test_demo_reset_is_operator_only_flag_gated_and_preserves_all_rows(tmp_path, monkeypatch):
    s = _seed(tmp_path / "reset.db")
    monkeypatch.setattr(web, "store", s)
    monkeypatch.delenv("LC_ALLOW_DEMO_RESET", raising=False)
    http = TestClient(web.app, raise_server_exceptions=False)

    lm_hdr = {"Authorization": "Bearer " + s.login("Demo Lineman", PINS["Demo Lineman"])["token"]}
    op_hdr = {"Authorization": "Bearer " + s.login("Demo Operator", PINS["Demo Operator"])["token"]}
    r_hdr = {"Authorization": "Bearer " + s.login("Ramesh", PINS["Ramesh"])["token"]}

    # Auth matrix
    assert http.get("/api/operator/storage").status_code == 401
    assert http.get("/api/operator/storage", headers=lm_hdr).status_code == 403
    assert http.post("/api/operator/demo-reset").status_code == 401
    assert http.post("/api/operator/demo-reset", headers=lm_hdr).status_code == 403
    assert http.post("/api/operator/demo-reset", headers=r_hdr).status_code == 403

    # Flag off -> 503
    assert http.get("/api/operator/storage", headers=op_hdr).json()["demo_reset_enabled"] is False
    assert http.post("/api/operator/demo-reset", headers=op_hdr).status_code == 503

    # Put a permit into RETURNING 0/3
    s.voice_as(lm_hdr["Authorization"].split()[1], "feeder number 2 pole 5 ki LC kavali")
    s.voice_as(lm_hdr["Authorization"].split()[1], "feeder 2 pole 5")
    assert s.decide_as(op_hdr["Authorization"].split()[1], "approve") is True
    s.voice_as(lm_hdr["Authorization"].split()[1], "LC return")

    monkeypatch.setenv("LC_ALLOW_DEMO_RESET", "on")
    assert http.get("/api/operator/storage", headers=op_hdr).json()["demo_reset_enabled"] is True
    res = http.post("/api/operator/demo-reset", headers=op_hdr)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True and body["closed_count"] == 1 and body["rows_preserved"] is True

    # Permit row and append-only audit rows remain intact (state moved to CANCELLED)
    with sqlite3.connect(s.path) as db:
        permits = db.execute("SELECT id, state FROM permits").fetchall()
        reset_ev = db.execute("SELECT action, from_state, to_state, detail FROM events WHERE action='demo_reset'").fetchall()
    assert permits == [(1, "CANCELLED")]
    assert len(reset_ev) == 1
    assert reset_ev[0][1] == "RETURNING" and reset_ev[0][2] == "CANCELLED"
    assert "rows_preserved=true" in (reset_ev[0][3] or "")


def test_storage_recovery_banner_wired_in_field_and_operator_ui():
    for needle in (
        'id="storage-banner"',
        'id="storage-banner-summary"',
        "checkStorageStatus(overview.storage,overview.latest_permit)",
        "lc_last_permit_seen",
        "Demo storage reset",
    ):
        assert needle in INDEX_HTML, needle
    for needle in (
        'id="op-storage-bar"',
        'id="op-storage-summary"',
        "checkOpStorageStatus(d.storage,p)",
        "Demo storage reset",
    ):
        assert needle in OPERATOR_HTML, needle


# ---------------------------------------------------------------------------
# 2. Return-waiting wording & progress counts (all 3 languages)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("lang,expected_parts,forbidden", [
    ("te-IN", ("ప్రారంభమైంది", "వేచి", "0/3", "Ramesh", "Suresh", "Mahesh"), ("ఆపి ఉంచాను",)),
    ("hi-IN", ("शुरू", "प्रतीक्षा", "0/3", "रमेश", "सुरेश", "महेश"), ("रोककर रखी",)),
    ("en-IN", ("waiting for crew confirmations", "0/3", "Ramesh", "Suresh", "Mahesh"), ()),
])
def test_return_started_wording_says_waiting_for_crew_with_count_and_names(lang, expected_parts, forbidden):
    s = {"state": "ACTIVE", "feeder": 2, "section": 5}
    reply = rules.handle(s, "LC return", ["Ramesh", "Suresh", "Mahesh"], lang)
    assert s["state"] == "RETURNING"
    for part in expected_parts:
        assert part in reply, f"Missing {part!r} in {reply!r}"
    for bad in forbidden:
        assert bad not in reply, f"Forbidden misleading wording {bad!r} in {reply!r}"


@pytest.mark.parametrize("lang", ("te-IN", "hi-IN", "en-IN"))
def test_crew_progress_counts_advance_0_to_3_in_replies(lang):
    s = {"state": "ACTIVE", "feeder": 2, "section": 5}
    r0 = rules.handle(s, "LC return", ["Ramesh", "Suresh", "Mahesh"], lang)
    r1 = rules.handle(s, "Ramesh clear", ["Ramesh", "Suresh", "Mahesh"], lang)
    r2 = rules.handle(s, "Suresh clear", ["Ramesh", "Suresh", "Mahesh"], lang)
    r3 = rules.handle(s, "Mahesh clear", ["Ramesh", "Suresh", "Mahesh"], lang)
    assert "0/3" in r0
    assert "1/3" in r1
    assert "2/3" in r2
    assert s["state"] == "RETURNED"
    assert r3.strip()


# ---------------------------------------------------------------------------
# 3. Skip / Stop audio button (playback-only, never changes state)
# ---------------------------------------------------------------------------

def test_skip_audio_button_present_and_playback_only():
    for needle in (
        'id="skip-audio-btn"',
        'aria-label="Skip spoken audio reply"',
        "function stopReplyAudio()",
        "Playback-only stop: never calls an API or modifies permit state.",
        "$('skip-audio-btn')?.addEventListener('click',stopReplyAudio)",
        "Audio skipped — ready for voice input",
        "min-height:44px",
        "stopReplyAudio();",
    ):
        assert needle in INDEX_HTML, needle
    fn_start = INDEX_HTML.index("function stopReplyAudio()")
    fn_end = INDEX_HTML.index("$('skip-audio-btn')?.addEventListener")
    body = INDEX_HTML[fn_start:fn_end]
    assert "api(" not in body and "fetch(" not in body


# ---------------------------------------------------------------------------
# 4. Safety before YES in ACTIVE replies (all 3 languages)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("lang,safety_terms,yes_word", [
    ("en-IN", ("testing", "earthing", "official utility procedure"), "yes"),
    ("te-IN", ("టెస్టింగ్", "ఎర్తింగ్", "అధికారిక విధానం"), "అవును సార్"),
    ("hi-IN", ("टेस्टिंग", "अर्थिंग", "आधिकारिक प्रक्रिया"), "हाँ सर"),
])
def test_active_can_i_work_places_safety_checks_before_yes(lang, safety_terms, yes_word):
    out = personality.status_answer(
        "can_i_work",
        "ACTIVE",
        lang,
        {"id": 2, "feeder_id": 2, "feeder_name": "mango", "section": 5, "state": "ACTIVE"},
    )
    low = out.lower()
    yes_pos = low.find(yes_word.lower())
    assert yes_pos != -1, out
    for term in safety_terms:
        pos = low.find(term.lower())
        assert pos != -1, f"Missing {term!r} in {out!r}"
        assert pos < yes_pos, f"Expected {term!r} ({pos}) BEFORE {yes_word!r} ({yes_pos}) in {out!r}"


@pytest.mark.parametrize("state", ("IDLE", "READBACK", "APPROVAL", "RETURNING", "RETURNED"))
@pytest.mark.parametrize("lang,no_word", [
    ("en-IN", "no"),
    ("te-IN", "కాదు"),
    ("hi-IN", "नहीं"),
])
def test_non_active_can_i_work_still_answers_no(state, lang, no_word):
    out = personality.status_answer(
        "can_i_work",
        state,
        lang,
        {"id": 2, "feeder_id": 2, "feeder_name": "mango", "section": 5, "state": state, "cleared_count": 0, "total_count": 3},
    )
    assert no_word in out.lower()
