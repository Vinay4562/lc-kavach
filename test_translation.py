import sqlite3

import pytest
from fastapi.testclient import TestClient

import app as web
import auth
import translation

PINS = {
    "Demo Lineman": "111222",
    "Demo Operator": "333444",
    "Ramesh": "555666",
    "Suresh": "777888",
    "Mahesh": "999000",
}


@pytest.fixture
def setup(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "mayura.db")
    for name, pin in PINS.items():
        store.set_pin(name, pin)
    monkeypatch.setattr(web, "store", store)
    http = TestClient(web.app)

    def headers(name):
        return {"Authorization": "Bearer " + store.login(name, PINS[name])["token"]}

    return store, http, headers


def payload(**overrides):
    data = {
        "text": "Feeder number 2 is awaiting operator review.",
        "source_language_code": "en-IN",
        "target_language_code": "te-IN",
        "mode": "formal",
        "output_script": "fully-native",
        "numerals_format": "international",
    }
    data.update(overrides)
    return data


def test_translation_config_is_operator_only_and_disabled_by_default(setup, monkeypatch):
    _, http, headers = setup
    monkeypatch.delenv("LC_MAYURA_ENABLED", raising=False)
    assert http.get("/api/operator/translation/config").status_code == 401
    assert http.get("/api/operator/translation/config", headers=headers("Demo Lineman")).status_code == 403
    response = http.get("/api/operator/translation/config", headers=headers("Demo Operator"))
    assert response.status_code == 200
    assert response.json()["enabled"] is False
    assert response.json()["model"] == "mayura:v1"
    assert set(response.json()["languages"]) == set(translation.LANGUAGES)


def test_non_operator_cannot_call_translation(setup):
    _, http, headers = setup
    assert http.post("/api/operator/translate", headers=headers("Demo Lineman"), json=payload()).status_code == 403
    assert http.post("/api/operator/translate", json=payload()).status_code == 401


def test_disabled_translation_fails_closed_without_provider_call(setup, monkeypatch):
    _, http, headers = setup
    monkeypatch.setenv("LC_MAYURA_ENABLED", "off")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only-key")
    monkeypatch.setattr(translation, "SarvamAI", lambda **_: pytest.fail("provider client must not be created"))
    response = http.post("/api/operator/translate", headers=headers("Demo Operator"), json=payload())
    assert response.status_code == 503
    assert "disabled" in response.json()["detail"].lower()


@pytest.mark.parametrize("changes", [
    {"text": "   "}, {"text": "x" * 1001}, {"source_language_code": "xx-IN"},
    {"target_language_code": "auto"}, {"source_language_code": "en-IN", "target_language_code": "en-IN"},
    {"mode": "unsafe-mode"}, {"output_script": "ascii-maybe"},
    {"numerals_format": "guess"}, {"speaker_gender": "Unknown"}, {"text": "bad\u0000text"},
])
def test_invalid_translation_inputs_are_rejected_before_provider_call(setup, monkeypatch, changes):
    _, http, headers = setup
    monkeypatch.setenv("LC_MAYURA_ENABLED", "on")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only-key")
    monkeypatch.setattr(translation, "translate_text", lambda **_: pytest.fail("provider must not be called"))
    response = http.post("/api/operator/translate", headers=headers("Demo Operator"), json=payload(**changes))
    assert response.status_code == 422


def test_successful_translation_returns_advisory_text_and_audits_without_content(setup, monkeypatch):
    store, http, headers = setup
    monkeypatch.setenv("LC_MAYURA_ENABLED", "on")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only-key")
    calls = []

    def fake_translate(**kwargs):
        calls.append(kwargs)
        return {"translated_text": "ఫీడర్ నంబర్ 2 ఆపరేటర్ సమీక్ష కోసం వేచి ఉంది.",
                "source_language_code": "en-IN", "target_language_code": "te-IN", "model": "mayura:v1"}

    monkeypatch.setattr(translation, "translate_text", fake_translate)
    response = http.post("/api/operator/translate", headers=headers("Demo Operator"), json=payload())
    assert response.status_code == 200
    assert response.json()["model"] == "mayura:v1"
    assert response.json()["translated_text"].startswith("ఫీడర్")
    assert calls[0]["text"] == payload()["text"]
    with sqlite3.connect(store.path) as db:
        event = db.execute("SELECT action,detail FROM events ORDER BY id DESC LIMIT 1").fetchone()
        assert event[0] == "mayura_translation_completed"
        assert "content=not_stored" in event[1]
        assert payload()["text"] not in event[1]
    assert store.status()["state"] == "IDLE"


def test_translation_provider_failure_returns_generic_error_and_does_not_audit_success(setup, monkeypatch):
    store, http, headers = setup
    monkeypatch.setenv("LC_MAYURA_ENABLED", "on")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only-key")

    def fail(**kwargs):
        raise translation.TranslationUnavailable("Translation service is temporarily unavailable.")

    monkeypatch.setattr(translation, "translate_text", fail)
    response = http.post("/api/operator/translate", headers=headers("Demo Operator"), json=payload())
    assert response.status_code == 503
    with sqlite3.connect(store.path) as db:
        assert db.execute("SELECT COUNT(*) FROM events WHERE action='mayura_translation_completed'").fetchone()[0] == 0
    assert store.status()["state"] == "IDLE"


def test_sdk_call_uses_explicit_mayura_model_timeout_and_no_retries(monkeypatch):
    monkeypatch.setenv("LC_MAYURA_ENABLED", "on")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only-key")
    captured = {}

    class FakeText:
        def translate(self, **kwargs):
            captured["kwargs"] = kwargs
            from types import SimpleNamespace
            return SimpleNamespace(translated_text="నమస్కారం", source_language_code="en-IN")

    class FakeClient:
        def __init__(self, **kwargs):
            captured["client"] = kwargs
            self.text = FakeText()

    monkeypatch.setattr(translation, "SarvamAI", FakeClient)
    result = translation.translate_text(text="Hello", source_language_code="en-IN",
                                        target_language_code="te-IN")
    assert result["translated_text"] == "నమస్కారం"
    assert captured["client"] == {"api_subscription_key": "test-only-key", "timeout": 12.0}
    assert captured["kwargs"]["model"] == "mayura:v1"
    assert captured["kwargs"]["request_options"] == {"max_retries": 0}


def test_translation_endpoint_has_its_own_rate_limit(setup, monkeypatch):
    _, http, headers = setup
    monkeypatch.setenv("LC_MAYURA_ENABLED", "on")
    monkeypatch.setenv("SARVAM_API_KEY", "test-only-key")
    monkeypatch.setenv("RATE_TRANSLATE_PER_MIN", "1")
    monkeypatch.setattr(translation, "translate_text", lambda **_: {
        "translated_text": "అనువాదం", "source_language_code": "en-IN",
        "target_language_code": "te-IN", "model": "mayura:v1"})
    operator = headers("Demo Operator")
    assert http.post("/api/operator/translate", headers=operator, json=payload()).status_code == 200
    assert http.post("/api/operator/translate", headers=operator, json=payload()).status_code == 429
