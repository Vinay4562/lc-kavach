from types import SimpleNamespace as NS
from fastapi.testclient import TestClient
import app as web
import auth
from conftest import WAV
from rules import decide, handle


def test_hindi_voice_request_uses_hindi_saaras_and_bulbul(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "hindi.db")
    store.set_pin("Demo Lineman", "111222")
    token = store.login("Demo Lineman", "111222")["token"]
    monkeypatch.setattr(web, "store", store)
    monkeypatch.setenv("EXTRACTION", "off")
    calls = {"stt": [], "tts": []}
    def transcribe(**kwargs):
        calls["stt"].append(kwargs)
        return NS(transcript="फीडर नंबर दो पोल पांच के लिए एलसी चाहिए")
    def tts(**kwargs):
        calls["tts"].append(kwargs)
        return NS(audios=["U1RZTkVUSUM="])
    provider = NS(speech_to_text=NS(transcribe=transcribe), text_to_speech=NS(convert=tts))
    monkeypatch.setattr(web, "client", lambda: provider)
    http = TestClient(web.app)
    response = http.post("/voice", headers={"Authorization": "Bearer " + token},
        data={"language_code": "hi-IN"}, files={"audio": ("hindi.wav", WAV, "audio/wav")})
    assert response.status_code == 200
    assert response.json()["state"] == "READBACK"
    assert response.json()["transcript"] == "फीडर नंबर दो पोल पांच के लिए एलसी चाहिए"
    assert calls["stt"][0]["model"] == "saaras:v4"
    assert calls["stt"][0]["language_code"] == "hi-IN"
    assert calls["tts"][0]["language_code"] == "hi-IN"
    assert calls["tts"][0]["speaker"] == web.TTS_HI_SPEAKER

    # A matching Hindi read-back is required before operator approval.
    def transcribe_readback(**kwargs):
        calls["stt"].append(kwargs)
        return NS(transcript="फीडर नंबर 2 पोल 5")
    provider.speech_to_text.transcribe = transcribe_readback
    readback = http.post("/voice", headers={"Authorization": "Bearer " + token},
        data={"language_code": "hi-IN"}, files={"audio": ("readback.wav", WAV, "audio/wav")})
    assert readback.status_code == 200
    assert readback.json()["state"] == "APPROVAL"
    assert "ऑपरेटर" in readback.json()["reply"]
    assert calls["tts"][-1]["language_code"] == "hi-IN"


def test_voice_rejects_unsupported_language_before_provider_call(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "bad-language.db")
    store.set_pin("Demo Lineman", "111222")
    token = store.login("Demo Lineman", "111222")["token"]
    monkeypatch.setattr(web, "store", store)
    monkeypatch.setattr(web, "client", lambda: (_ for _ in ()).throw(AssertionError("provider must not be called")))
    response = TestClient(web.app).post("/voice", headers={"Authorization": "Bearer " + token},
        data={"language_code": "xx-XX"}, files={"audio": ("bad.wav", WAV, "audio/wav")})
    assert response.status_code == 422
    assert store.status() == {"state": "IDLE"}


def test_hindi_deterministic_rules_fail_closed_and_require_each_crew_member():
    session = {}
    first = handle(session, "फीडर नंबर दो पोल पांच के लिए एलसी चाहिए", language_code="hi-IN")
    assert session == {"state": "READBACK", "feeder": 2, "section": 5}
    assert "फीडर 2" in first

    mismatch = handle(session, "फीडर नंबर 2 पोल 4", language_code="hi-IN")
    assert session == {}
    assert "मेल नहीं" in mismatch

    handle(session, "फीडर नंबर दो पोल पांच के लिए एलसी चाहिए", language_code="hi-IN")
    handle(session, "फीडर नंबर 2 पोल 5", language_code="hi-IN")
    assert session["state"] == "APPROVAL"
    assert decide(session, True) is True
    handle(session, "LC वापस", language_code="hi-IN")
    assert session["state"] == "RETURNING"

    handle(session, "रमेश क्लियर", language_code="hi-IN")
    handle(session, "सुरेश क्लियर", language_code="hi-IN")
    handle(session, "महेश साफ नहीं", language_code="hi-IN")
    assert session["state"] == "RETURNING"
    handle(session, "महेश क्लियर", language_code="hi-IN")
    assert session["state"] == "RETURNED"


def test_hindi_cancel_and_question_do_not_advance_workflow():
    session = {}
    handle(session, "फीडर नंबर दो पोल पांच के लिए एलसी चाहिए", language_code="hi-IN")
    handle(session, "फीडर नंबर 2 पोल 5?", language_code="hi-IN")
    assert session == {}
    handle(session, "फीडर नंबर दो पोल पांच के लिए एलसी चाहिए", language_code="hi-IN")
    handle(session, "रद्द करें", language_code="hi-IN")
    assert session == {}


def test_hindi_devanagari_numerals_are_normalized():
    session = {}
    handle(session, "फीडर नंबर २ पोल ५ के लिए एलसी चाहिए", language_code="hi-IN")
    assert session == {"state": "READBACK", "feeder": 2, "section": 5}
