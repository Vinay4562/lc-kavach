import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app
import operator_summary
from auth import AuthStore


class FakeClient:
    def __init__(self, content, finish_reason="stop"):
        self.content = content
        self.finish_reason = finish_reason
        self.chat = SimpleNamespace(completions_v2=self.complete)
        self.kwargs = None

    def complete(self, **kwargs):
        self.kwargs = kwargs
        return SimpleNamespace(choices=[SimpleNamespace(
            finish_reason=self.finish_reason,
            message=SimpleNamespace(content=self.content))])


def valid_payload():
    return {
        "headline": "Two permits remain in workflow",
        "workflow_summary": "Recorded states show two open permits. Dashboard records are not proof of field safety.",
        "recorded_observations": ["Two open permits are recorded."],
        "pending_items": ["One crew confirmation is not recorded."],
        "human_review_items": [],
    }


@pytest.fixture
def operator_env(tmp_path, monkeypatch):
    store = AuthStore(tmp_path / "operator-summary.db")
    store.set_pin("Demo Operator", "123456")
    token = store.login("Demo Operator", "123456")["token"]
    monkeypatch.setattr(app, "store", store)
    monkeypatch.setenv("LC_OPERATOR_AI_SUMMARY_ENABLED", "off")
    return store, {"Authorization": "Bearer " + token}


def test_summary_uses_105b_strict_schema_and_validates_output():
    fake = FakeClient(json.dumps(valid_payload()))
    result = operator_summary.summarize(fake, '{"scope":"SYNTHETIC_DEMO_ONLY"}')
    assert result.headline.startswith("Two permits")
    assert fake.kwargs["model"] == "sarvam-105b"
    assert fake.kwargs["response_format"]["json_schema"]["strict"] is True
    assert fake.kwargs["request_options"]["max_retries"] == 0


def test_summary_rejects_extra_fields():
    payload = valid_payload() | {"permit_decision": "approve"}
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(payload)), "{}")


@pytest.mark.parametrize("finish", ["length", "content_filter"])
def test_summary_rejects_incomplete_provider_response(finish):
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(FakeClient(json.dumps(valid_payload()), finish), "{}")


def test_summary_fails_closed_on_provider_error():
    class Broken:
        chat = SimpleNamespace(completions_v2=lambda **kwargs: (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(operator_summary.SummaryUnavailable):
        operator_summary.summarize(Broken(), "{}")


def test_summary_config_requires_operator_and_is_disabled_by_default(operator_env):
    store, headers = operator_env
    http = TestClient(app.app)
    assert http.get("/api/operator/ai-summary/config").status_code == 401
    assert http.get("/api/operator/ai-summary/config", headers=headers).json()["enabled"] is False
    assert http.post("/api/operator/ai-summary", headers=headers).status_code == 503


def test_summary_endpoint_is_read_only_and_returns_advisory_payload(operator_env, monkeypatch):
    store, headers = operator_env
    monkeypatch.setenv("LC_OPERATOR_AI_SUMMARY_ENABLED", "on")
    fake = FakeClient(json.dumps(valid_payload()))
    monkeypatch.setattr(app, "client", lambda: fake)
    db = store._connect()
    try:
        before = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        db.close()
    response = TestClient(app.app).post("/api/operator/ai-summary", headers=headers)
    db = store._connect()
    try:
        after = db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    finally:
        db.close()
    assert response.status_code == 200
    assert response.json()["advisory_only"] is True
    assert response.json()["electrical_safety_assessment"] is False
    assert before == after


def test_summary_endpoint_handles_client_initialization_failure(operator_env, monkeypatch):
    store, headers = operator_env
    monkeypatch.setenv("LC_OPERATOR_AI_SUMMARY_ENABLED", "on")
    monkeypatch.setattr(app, "client", lambda: (_ for _ in ()).throw(RuntimeError("SDK init failed")))
    response = TestClient(app.app).post("/api/operator/ai-summary", headers=headers)
    assert response.status_code == 503
    assert "temporarily unavailable" in response.json()["detail"]



def test_operator_snapshot_includes_sanitized_permit_and_return_confirmation_details(operator_env):
    store, _ = operator_env
    db = store._connect()
    try:
        db.execute("INSERT INTO feeders(id,name) VALUES(1,'Mango')")
        db.execute("INSERT INTO users(id,name,role) VALUES(10,'Synthetic Lineman','lineman')")
        db.execute("INSERT INTO users(id,name,role) VALUES(11,'Crew One','crew')")
        db.execute("INSERT INTO users(id,name,role) VALUES(12,'Crew Two','crew')")
        db.execute("INSERT INTO permits(id,feeder_id,section,state,holder_id,created_at,updated_at) VALUES(6,1,5,'RETURNING',10,'2026-12-25T10:00:00+00:00','2026-12-25T10:01:00+00:00')")
        db.execute("INSERT INTO permit_crew(permit_id,user_id,cleared_at) VALUES(6,11,'2026-12-25T10:01:00+00:00')")
        db.execute("INSERT INTO permit_crew(permit_id,user_id,cleared_at) VALUES(6,12,NULL)")
        snapshot = json.loads(app._operator_summary_snapshot(db))
    finally:
        db.close()
    permit = snapshot["permits"][0]
    assert permit == {
        "permit_id": 6,
        "feeder": "Mango",
        "section": 5,
        "workflow_state": "RETURNING",
        "assigned_crew_count": 2,
        "recorded_clear_confirmations": 1,
        "return_confirmations_missing": 1,
    }
    serialized = json.dumps(snapshot)
    assert "Synthetic Lineman" not in serialized
    assert "Crew One" not in serialized
    assert "transcript" not in serialized.lower()


def test_operator_snapshot_does_not_label_active_crew_gaps_as_return_gaps(operator_env):
    store, _ = operator_env
    db = store._connect()
    try:
        db.execute("INSERT INTO feeders(id,name) VALUES(1,'Mango')")
        db.execute("INSERT INTO users(id,name,role) VALUES(10,'Synthetic Lineman','lineman')")
        db.execute("INSERT INTO users(id,name,role) VALUES(11,'Crew One','crew')")
        db.execute("INSERT INTO permits(id,feeder_id,section,state,holder_id,created_at,updated_at) VALUES(6,1,5,'ACTIVE',10,'2026-12-25T10:00:00+00:00','2026-12-25T10:01:00+00:00')")
        db.execute("INSERT INTO permit_crew(permit_id,user_id,cleared_at) VALUES(6,11,NULL)")
        snapshot = json.loads(app._operator_summary_snapshot(db))
    finally:
        db.close()
    permit = snapshot["permits"][0]
    assert permit["workflow_state"] == "ACTIVE"
    assert permit["return_confirmations_missing"] == 0
    assert permit["assigned_crew_count"] == 1
    assert permit["recorded_clear_confirmations"] == 0


def test_operator_snapshot_empty_database_reports_no_permits(operator_env):
    store, _ = operator_env
    db = store._connect()
    try:
        snapshot = json.loads(app._operator_summary_snapshot(db))
    finally:
        db.close()
    assert snapshot["permit_count"] == 0
    assert snapshot["permits"] == []
    assert snapshot["permit_states"] == {}
