import os
import tempfile
import pytest
from auth import AuthStore, AuthError
import reporting


@pytest.fixture
def store():
    fd, path = tempfile.mkstemp()
    os.close(fd)
    s = AuthStore(path)
    s.set_pin("Demo Operator", "123456")
    yield s
    os.unlink(path)


def _permit(db, stamp="2026-12-25T10:00:00+00:00", state="ACTIVE"):
    feeder_id = db.execute("SELECT id FROM feeders ORDER BY id LIMIT 1").fetchone()[0]
    holder_id = db.execute("SELECT id FROM users WHERE role='lineman' LIMIT 1").fetchone()[0]
    pid = db.execute(
        "INSERT INTO permits(feeder_id,section,state,holder_id,created_at,updated_at) "
        "VALUES(?,5,?,?,?,?)", (feeder_id, state, holder_id, stamp, stamp)
    ).lastrowid
    return pid, feeder_id


def test_empty_reporting_views(store):
    db = store._connect()
    try:
        assert reporting.permit_history(db) == []
        assert len(reporting.audit_history(db)) == 1
        assert reporting.report_summary(db)["permit_count"] == 0
        assert len(reporting.feeder_board(db)) >= 1
        assert "permit_id" in reporting.permit_csv(db)
        assert "event_id" in reporting.audit_csv(db)
    finally:
        db.close()


def test_operator_only_read_routes(store, monkeypatch):
    import app
    token = store.login("Demo Operator", "123456")["token"]
    monkeypatch.setattr(app, "store", store)
    assert app.permit_history(100, token)["items"] == []
    assert app.report_summary(token)["scope"] == "SYNTHETIC_DEMO_ONLY"
    with pytest.raises(AuthError):
        app.permit_history(100, "bad-token")


def test_feeder_board_never_claims_charge_safety(store):
    db = store._connect()
    try:
        for row in reporting.feeder_board(db):
            assert row["charge_safety"] == "NOT_ASSESSED_BY_THIS_PROTOTYPE"
    finally:
        db.close()


def test_feeder_board_counts_permits_not_joined_crew_rows(store):
    db = store._connect()
    try:
        pid, feeder_id = _permit(db, state="RETURNING")
        crew_ids = [r[0] for r in db.execute(
            "SELECT id FROM users WHERE role='crew' ORDER BY id LIMIT 3")]
        db.executemany("INSERT INTO permit_crew(permit_id,user_id) VALUES(?,?)",
                       [(pid, uid) for uid in crew_ids])
        rows = reporting.feeder_board(db)
        row = next(x for x in rows if x["feeder_id"] == feeder_id)
        assert row["open_permits"] == 1
        assert row["returning_permits"] == 1
        assert row["crew_confirmations_required"] == 3
        assert row["crew_confirmations_recorded"] == 0
    finally:
        db.close()


def test_phase9_searchable_audit_filters_and_pagination(store):
    db = store._connect()
    try:
        pid, _ = _permit(db)
        operator_id = db.execute("SELECT id FROM users WHERE role='operator' LIMIT 1").fetchone()[0]
        db.execute(
            "INSERT INTO events(permit_id,actor,action,transcript,from_state,to_state,created_at,actor_id) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (pid, "Demo Operator", "operator_reviewed", "private transcript", "APPROVAL",
             "ACTIVE", "2026-12-25T10:01:00+00:00", operator_id))
        db.execute(
            "INSERT INTO events(permit_id,actor,action,from_state,to_state,created_at,actor_id) "
            "VALUES(?,?,?,?,?,?,?)",
            (pid, "Demo Operator", "operator_note", "ACTIVE", "ACTIVE",
             "2026-12-25T10:02:00+00:00", operator_id))
        result = reporting.searchable_audit(
            db, q="operator", action="operator_reviewed", permit_id=pid,
            from_date="2026-12-25", to_date="2026-12-25", limit=1, offset=0)
        assert result["total"] == 1
        assert len(result["items"]) == 1
        assert result["items"][0]["action"] == "operator_reviewed"
        assert "transcript" not in result["items"][0]
        assert "private transcript" not in str(result)
        assert reporting.searchable_audit(db, q="operator", limit=1, offset=1)["offset"] == 1
        with pytest.raises(ValueError):
            reporting.searchable_audit(db, from_date="not-a-date")
        with pytest.raises(ValueError):
            reporting.searchable_audit(db, from_date="2026-12-26", to_date="2026-12-25")
    finally:
        db.close()


def test_phase9_timeline_analytics_and_operator_activity_are_read_only(store):
    db = store._connect()
    try:
        pid, feeder_id = _permit(db)
        crew_id = db.execute("SELECT id FROM users WHERE role='crew' ORDER BY id LIMIT 1").fetchone()[0]
        db.execute("INSERT INTO permit_crew(permit_id,user_id) VALUES(?,?)", (pid, crew_id))
        operator_id = db.execute("SELECT id FROM users WHERE role='operator' LIMIT 1").fetchone()[0]
        db.execute(
            "INSERT INTO events(permit_id,actor,action,transcript,from_state,to_state,created_at,actor_id) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (pid, "Demo Operator", "approval", "do not expose", "APPROVAL", "ACTIVE",
             "2026-12-25T10:01:00+00:00", operator_id))
        timeline = reporting.permit_timeline(db, pid)
        assert timeline["permit"]["id"] == pid
        assert timeline["events"][0]["action"] == "approval"
        assert timeline["crew"][0]["confirmed"] is False
        assert "transcript" not in timeline["events"][0]
        assert reporting.permit_timeline(db, pid + 9999) is None
        stats = reporting.analytics(db, "2026-12-25", "2026-12-25")
        assert stats["permit_count"] == 1
        assert stats["permit_states"] == {"ACTIVE": 1}
        assert stats["daily_permits"] == [{"date": "2026-12-25", "count": 1}]
        assert next(x for x in stats["feeder_distribution"] if x["feeder_id"] == feeder_id)["permit_count"] == 1
        activity = reporting.operator_activity(db, "2026-12-25", "2026-12-25")
        assert activity["items"][0]["operator"] == "Demo Operator"
        assert activity["items"][0]["event_count"] == 1
        assert db.execute("SELECT state FROM permits WHERE id=?", (pid,)).fetchone()[0] == "ACTIVE"
    finally:
        db.close()


def test_phase9_pdf_exports_are_valid_pdf_bytes(store):
    db = store._connect()
    try:
        _permit(db)
        permit_pdf = reporting.permits_pdf(db)
        audit_pdf = reporting.audit_pdf(db)
        assert permit_pdf.startswith(b"%PDF-")
        assert audit_pdf.startswith(b"%PDF-")
        assert len(permit_pdf) > 500
        assert len(audit_pdf) > 500
    finally:
        db.close()


def test_phase9_api_endpoints_enforce_operator_role(store, monkeypatch):
    import app
    token = store.login("Demo Operator", "123456")["token"]
    monkeypatch.setattr(app, "store", store)
    assert app.operator_analytics_report(None, None, token)["scope"] == "SYNTHETIC_DEMO_ONLY"
    assert app.operator_activity_report(None, None, 100, token)["scope"] == "SYNTHETIC_DEMO_ONLY"
    with pytest.raises(Exception):
        app.searchable_operator_audit(None, None, None, None, None, None, 100, 0, "bad-token")
