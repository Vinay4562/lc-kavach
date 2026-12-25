import json
import logging
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

import app as web
import auth
from conftest import GOOD, WAV, make_wav, reply

ASK = "feeder number two pole 5 ki LC kavali"


def fail(error):
    def call(**kwargs):
        raise error
    return call


@pytest.fixture
def env(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "p3.db")
    store.set_pin("Demo Lineman", "111222")
    fake = NS(heard=ASK, calls=[], model=lambda **k: reply(json.dumps(GOOD)))

    def model(**kwargs):
        fake.calls.append(kwargs)
        return fake.model(**kwargs)

    fake.sarvam = NS(speech_to_text=NS(transcribe=lambda **k: NS(transcript=fake.heard)),
                     text_to_speech=NS(convert=lambda **k: NS(audios=["AAAA"])),
                     chat=NS(completions_v2=model))
    monkeypatch.setattr(web, "store", store)
    monkeypatch.setattr(web, "client", lambda: fake.sarvam)
    http = TestClient(web.app)
    http.headers["Authorization"] = "Bearer " + store.login("Demo Lineman", "111222")["token"]
    fake.store, fake.http = store, http
    fake.post = lambda data=WAV, kind="audio/wav": http.post("/voice", files={"audio": ("a.wav", data, kind)})
    return fake


def events(store):
    db = store._connect()
    try:
        return db.execute("SELECT action, detail FROM events ORDER BY id").fetchall()
    finally:
        db.close()


def assert_blocked(env, reason):
    res = env.post()
    assert res.status_code == 200 and env.store.status() == {"state": "IDLE"}
    assert f"extraction_blocked:{reason}" in [a for a, _ in events(env.store)]


def test_successful_extraction(env):
    assert env.post().json()["state"] == "READBACK"
    sent = env.calls[0]
    assert sent["model"] == "sarvam-105b" and sent["response_format"]["json_schema"]["strict"]
    assert json.loads([d for a, d in events(env.store) if a == "extraction"][0]) == GOOD


def test_model_not_called_after_request(env):
    env.post()
    env.heard = "feeder 2 pole 5"
    assert env.post().json()["state"] == "APPROVAL"
    assert len(env.calls) == 1


@pytest.mark.parametrize("content", [
    "not json", "```json\n{}\n```", "{}",
    json.dumps({**GOOD, "state": "ACTIVE"}),
    json.dumps({**GOOD, "intent": "approve"}),
    json.dumps({**GOOD, "section_identifier": 5}),
])
def test_malformed_or_invalid_output(env, content):
    env.model = lambda **k: reply(content)
    assert_blocked(env, "invalid_model_output")


def test_truncated_output(env):
    env.model = lambda **k: reply(json.dumps(GOOD), "length")
    assert_blocked(env, "invalid_model_output")


@pytest.mark.parametrize("change,reason", [
    ({"feeder_identifier": "99"}, "unknown_feeder"),
    ({"ambiguous_fields": ["feeder_identifier"]}, "ambiguous_fields"),
    ({"section_identifier": None, "missing_fields": ["section_identifier"]}, "missing_section"),
    ({"feeder_identifier": "3"}, "disagrees_with_rules"),
    ({"crew_names": ["Unknown Person"]}, "unlisted_crew"),
    ({"intent": "other"}, "intent_not_request"),
])
def test_model_can_block(env, change, reason):
    env.model = lambda **k: reply(json.dumps({**GOOD, **change}))
    assert_blocked(env, reason)


def test_model_cannot_create_a_request_the_rules_reject(env):
    env.heard = "feeder 2 LC kavali"
    env.post()
    assert env.store.status() == {"state": "IDLE"}


def test_model_timeout(env):
    env.model = fail(TimeoutError("timed out"))
    assert_blocked(env, "model_unavailable")


def test_speech_provider_error_is_sanitized_and_logged(env, monkeypatch, caplog):
    monkeypatch.setenv("SARVAM_API_KEY", "secret-key-123")
    env.sarvam.speech_to_text.transcribe = fail(RuntimeError("upstream secret-key-123 exploded"))
    with caplog.at_level(logging.ERROR, "lckavach"):
        res = env.post()
    assert res.status_code == 502 and "exploded" not in res.text
    assert "exploded" in caplog.text and "secret-key-123" not in caplog.text
    assert env.store.status() == {"state": "IDLE"}


def test_speech_failure_does_not_advance_existing_request(env):
    env.post()
    env.sarvam.speech_to_text.transcribe = fail(TimeoutError())
    assert env.post().status_code == 502
    assert env.store.status()["state"] == "READBACK"


def test_oversized_audio(env, monkeypatch):
    monkeypatch.setenv("MAX_AUDIO_BYTES", "5000")
    assert env.post(make_wav(1)).status_code == 413
    assert env.post(make_wav(0.3)).status_code == 413
    assert env.calls == [] and env.store.status() == {"state": "IDLE"}


@pytest.mark.parametrize("data,kind", [
    (b"0" * 4000, "audio/wav"), (WAV[:3000], "audio/wav"), (WAV, "audio/mpeg"),
])
def test_invalid_audio(env, data, kind):
    assert env.post(data, kind).status_code == 415
    assert env.calls == [] and env.store.status() == {"state": "IDLE"}


def test_voice_rate_limit(env, monkeypatch):
    monkeypatch.setenv("RATE_VOICE_PER_MIN", "1")
    env.post()
    env.heard = "feeder 2 pole 5"
    res = env.post()
    assert res.status_code == 429 and res.headers["retry-after"] == "60"
    assert env.store.status()["state"] == "READBACK"


def test_login_rate_limit(env, monkeypatch):
    monkeypatch.setenv("RATE_LOGIN_PER_MIN", "2")
    codes = [env.http.post("/login", json={"name": "x", "pin": "1"}).status_code for _ in range(3)]
    assert codes == [401, 401, 429]


def test_extraction_can_be_switched_off(env, monkeypatch):
    monkeypatch.setenv("EXTRACTION", "off")
    assert env.post().json()["state"] == "READBACK" and env.calls == []
