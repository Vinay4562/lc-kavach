from types import SimpleNamespace as NS
from fastapi.testclient import TestClient
import app as web
import auth
from conftest import WAV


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
