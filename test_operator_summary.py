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
