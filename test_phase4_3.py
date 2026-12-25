import json
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

import app as web
import auth
from conftest import GOOD, WAV, reply

PINS = {
    "Demo Lineman": "111222",
    "Demo Operator": "333444",
    "Ramesh": "555666",
    "Suresh": "777888",
    "Mahesh": "999000",
}


@pytest.fixture
def workflow(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "phase4_3.db")
    for name, pin in PINS.items():
        store.set_pin(name, pin)

    # Deterministic provider double: exercises the real HTTP/audio/auth/workflow
    # path without making paid network calls or using real-world data.
    transcripts = []
    provider_calls = {"stt": 0, "tts": 0, "extract": 0}

    def transcribe(**kwargs):
        provider_calls["stt"] += 1
        assert kwargs["model"] == "saaras:v4"
        return NS(transcript=transcripts.pop(0))

    def tts(**kwargs):
        provider_calls["tts"] += 1
        return NS(audios=["U1lOVEhFVElDLVZPSUNF"])

    def extract(**kwargs):
        provider_calls["extract"] += 1
        assert kwargs["model"] == "sarvam-105b"
        return reply(json.dumps(GOOD))

    provider = NS(
        speech_to_text=NS(transcribe=transcribe),
        text_to_speech=NS(convert=tts),
        chat=NS(completions_v2=extract),
    )
    monkeypatch.setattr(web, "store", store)
    monkeypatch.setattr(web, "client", lambda: provider)
    http = TestClient(web.app)
    return NS(store=store, http=http, transcripts=transcripts, calls=provider_calls)


def auth_header(flow, name):
    token = flow.store.login(name, PINS[name])["token"]
    return {"Authorization": f"Bearer {token}"}


def send_voice(flow, headers, phrase):
    flow.transcripts.append(phrase)
    response = flow.http.post(
        "/voice", headers=headers,
        files={"audio": ("synthetic.wav", WAV, "audio/wav")},
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_complete_voice_workflow_through_authenticated_http_routes(workflow):
    lineman = auth_header(workflow, "Demo Lineman")
    operator = auth_header(workflow, "Demo Operator")
    crew = {name: auth_header(workflow, name) for name in ("Ramesh", "Suresh", "Mahesh")}

    # Request and spoken read-back.
    requested = send_voice(workflow, lineman, "Feeder number two pole 5 ki LC kavali")
    assert requested["state"] == "READBACK"
    assert requested["transcript"] == "Feeder number two pole 5 ki LC kavali"

    readback = send_voice(workflow, lineman, "Feeder 2 pole 5")
    assert readback["state"] == "APPROVAL"

    dashboard = workflow.http.get("/dashboard", headers=operator).json()
    assert dashboard["permit"]["state"] == "APPROVAL"
    assert (dashboard["permit"]["feeder_id"], dashboard["permit"]["section"]) == (2, 5)

    # Explicit human operator decision is required.
    approved = workflow.http.post("/decide/approve", headers=operator)
    assert approved.status_code == 200
    assert approved.json()["state"] == "ACTIVE"

    # Lineman initiates return; individual crew accounts must acknowledge.
    returning = send_voice(workflow, lineman, "LC return")
    assert returning["state"] == "RETURNING"

    for name in ("Ramesh", "Suresh", "Mahesh"):
        own_status = workflow.http.get("/crew-status", headers=crew[name]).json()
        assert own_status["confirmation_required"] is True
        assert own_status["confirmed"] is False
        voice = send_voice(workflow, crew[name], f"{name} clear")
        assert voice["state"] in ("RETURNING", "RETURNED")
        assert workflow.http.get("/crew-status", headers=crew[name]).json()["confirmed"] is True

    final = workflow.http.get("/dashboard", headers=operator).json()
    assert final["permit"]["state"] == "RETURNED"
    assert len(final["crew"]) == 3
    assert all(member["cleared"] for member in final["crew"])

    actions = [event["action"] for event in final["audit"]]
    assert "request" in actions
    assert "readback_ok" in actions
    assert "approval" in actions
    assert "return_requested" in actions
    assert actions.count("crew_confirmed") == 2
    assert "returned" in actions
    assert all("transcript" not in event for event in final["audit"])

    # Exactly the request requires 105B extraction; crew voice is not identity proof.
    assert workflow.calls["extract"] == 1
    assert workflow.calls["stt"] == 6
    assert workflow.calls["tts"] == 6


def test_voice_confirmation_cannot_be_submitted_by_another_crew_account(workflow):
    lineman = auth_header(workflow, "Demo Lineman")
    operator = auth_header(workflow, "Demo Operator")
    ramesh = auth_header(workflow, "Ramesh")
    suresh = auth_header(workflow, "Suresh")

    send_voice(workflow, lineman, "Feeder number two pole 5 ki LC kavali")
    send_voice(workflow, lineman, "Feeder 2 pole 5")
    assert workflow.http.post("/decide/approve", headers=operator).status_code == 200
    send_voice(workflow, lineman, "LC return")

    workflow.transcripts.append("Ramesh clear")
    denied = workflow.http.post(
        "/voice", headers=suresh,
        files={"audio": ("synthetic.wav", WAV, "audio/wav")},
    )
    assert denied.status_code == 403
    assert workflow.http.get("/crew-status", headers=ramesh).json()["confirmed"] is False
    assert workflow.http.get("/crew-status", headers=suresh).json()["confirmed"] is False


def test_voice_workflow_is_fail_closed_when_speech_provider_fails(workflow, monkeypatch):
    lineman = auth_header(workflow, "Demo Lineman")

    class BrokenProvider:
        def transcribe(self, **kwargs):
            raise TimeoutError("synthetic provider outage")

    provider = NS(
        speech_to_text=NS(transcribe=BrokenProvider().transcribe),
        text_to_speech=NS(convert=lambda **kwargs: NS(audios=["unused"])),
        chat=NS(completions_v2=lambda **kwargs: reply(json.dumps(GOOD))),
    )
    monkeypatch.setattr(web, "client", lambda: provider)
    response = workflow.http.post(
        "/voice", headers=lineman,
        files={"audio": ("synthetic.wav", WAV, "audio/wav")},
    )
    assert response.status_code == 502
    assert workflow.store.status() == {"state": "IDLE"}
