"""Mocked unit and integration tests for optional flag-gated Sarvam Prism advisory check."""
import json
import sqlite3
from types import SimpleNamespace as NS

import pytest

import app as web
import auth
import prism_check
from conftest import GOOD, reply


class FakeDecisionsClient:
    def __init__(self, amb=0.05, neg=0.05, error=None, raw_response=None):
        self.calls = []
        self._amb = amb
        self._neg = neg
        self._error = error
        self._raw = raw_response
        self.decisions = NS(create=self._create)
        self.chat = NS(completions_v2=lambda **k: reply(json.dumps(GOOD)))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._error is not None:
            raise self._error
        if self._raw is not None:
            return self._raw
        return NS(
            model="sarvam-prism",
            answers={
                "ambiguous": NS(noul=self._amb),
                "negation_or_cancel": NS(noul=self._neg),
            },
            usage=NS(input_tokens=42, output_tokens=0),
        )


def test_prism_disabled_by_default_makes_no_provider_call(monkeypatch):
    monkeypatch.delenv("LC_PRISM_ENABLED", raising=False)
    fake = FakeDecisionsClient(amb=0.99)
    veto, detail = prism_check.check_request(fake, "feeder 2 pole 5 ki LC kavali")
    assert veto is None
    assert json.loads(detail)["verdict"] == "disabled"
    assert fake.calls == []


def test_prism_clear_verdict_and_wire_contract(monkeypatch):
    monkeypatch.setenv("LC_PRISM_ENABLED", "on")
    fake = FakeDecisionsClient(amb=0.12, neg=0.04)
    text = "Feeder number 2 pole 5 ki LC kavali"
    veto, detail = prism_check.check_request(fake, text, timeout=6.0, threshold_value=0.7)
    assert veto is None
    parsed = json.loads(detail)
    assert parsed == {
        "provider": "sarvam-prism",
        "verdict": "clear",
        "content": "not_stored",
        "amb_band": "low",
        "neg_band": "low",
    }
    assert text not in detail
    assert len(fake.calls) == 1
    sent = fake.calls[0]
    assert sent["model"] == "sarvam-prism"
    assert sent["state"] == text
    assert set(sent["questions"]) == {"ambiguous", "negation_or_cancel"}
    assert sent["questions"]["ambiguous"]["type"] == "noul"
    assert sent["request_options"] == {"timeout_in_seconds": 6.0, "max_retries": 0}


def test_prism_blocks_ambiguous_and_negation_without_leaking_transcript(monkeypatch):
    monkeypatch.setenv("LC_PRISM_ENABLED", "on")
    secret_phrase = "Ramesh private phone 99999 feeder 2 pole 5"

    veto1, detail1 = prism_check.check_request(FakeDecisionsClient(amb=0.88, neg=0.10), secret_phrase)
    assert veto1 == "prism_blocked:ambiguous"
    assert json.loads(detail1)["verdict"] == "ambiguous_blocked"
    assert json.loads(detail1)["content"] == "not_stored"
    assert secret_phrase not in detail1
    assert "99999" not in detail1

    veto2, detail2 = prism_check.check_request(FakeDecisionsClient(amb=0.10, neg=0.92), secret_phrase)
    assert veto2 == "prism_blocked:negation_or_cancel"
    assert json.loads(detail2)["verdict"] == "negation_blocked"
    assert secret_phrase not in detail2


@pytest.mark.parametrize("bad", [
    {"error": TimeoutError("network timeout")},
    {"error": RuntimeError("provider down")},
    {"raw_response": {"answers": {}}},
    {"raw_response": {"answers": {"ambiguous": {"noul": 1.5}, "negation_or_cancel": {"noul": 0.1}}}},
    {"raw_response": {"answers": {"ambiguous": {"noul": float("nan")}, "negation_or_cancel": {"noul": 0.1}}}},
    {"raw_response": {"answers": {"ambiguous": {"noul": True}, "negation_or_cancel": {"noul": 0.1}}}},
])
def test_prism_errors_and_bad_payloads_fall_back_safely(monkeypatch, bad):
    monkeypatch.setenv("LC_PRISM_ENABLED", "on")
    veto, detail = prism_check.check_request(FakeDecisionsClient(**bad), "feeder 2 pole 5")
    assert veto is None
    assert json.loads(detail)["verdict"] == "unavailable_fallback"


def test_prism_threshold_and_timeout_bounds(monkeypatch):
    monkeypatch.setenv("PRISM_THRESHOLD", "not-a-float")
    assert prism_check.threshold() == 0.7
    monkeypatch.setenv("PRISM_THRESHOLD", "0.05")
    assert prism_check.threshold() == 0.5
    monkeypatch.setenv("PRISM_THRESHOLD", "1.5")
    assert prism_check.threshold() == 0.99
    monkeypatch.setenv("PRISM_TIMEOUT_SECONDS", "999")
    assert prism_check.timeout_seconds() == 30.0


def test_request_gate_and_voice_flow_with_prism_enabled_and_disabled(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "prism.db")
    store.set_pin("Demo Lineman", "111222")
    monkeypatch.setattr(web, "store", store)
    web.limiter.hits.clear()
    lm = store.login("Demo Lineman", "111222")["token"]
    text = "feeder number two pole 5 ki LC kavali"

    # Flag off: Prism is never called and request reaches READBACK normally.
    monkeypatch.setenv("LC_PRISM_ENABLED", "off")
    monkeypatch.setenv("EXTRACTION", "on")
    fake_off = FakeDecisionsClient(amb=0.95)
    gate_off = web.request_gate(fake_off, lm, text)
    veto_off, detail_off = gate_off()
    assert veto_off is None and json.loads(detail_off) == GOOD
    assert fake_off.calls == []

    # Flag on + ambiguous verdict: blocks request, permit stays IDLE, audit omits transcript detail.
    monkeypatch.setenv("LC_PRISM_ENABLED", "on")
    monkeypatch.setenv("RATE_PRISM_PER_MIN", "5")
    fake_amb = FakeDecisionsClient(amb=0.91, neg=0.05)
    gate_amb = web.request_gate(fake_amb, lm, text)
    _, state = store.voice_as(lm, text, gate_amb)
    assert state == "IDLE"
    assert len(fake_amb.calls) == 1
    with sqlite3.connect(store.path) as db:
        action = db.execute("SELECT action FROM events WHERE action LIKE 'prism_blocked:%' ORDER BY id DESC LIMIT 1").fetchone()
        detail = db.execute("SELECT detail FROM events WHERE action='prism_check' ORDER BY id DESC LIMIT 1").fetchone()
    assert action and action[0] == "prism_blocked:ambiguous"
    assert detail and "ambiguous_blocked" in detail[0] and "not_stored" in detail[0]
    assert "amb_band" in detail[0]
    assert text not in detail[0]

    # Flag on + rate limit exceeded: safely falls back to existing deterministic + 105B path.
    monkeypatch.setenv("RATE_PRISM_PER_MIN", "0")
    fake_rl = FakeDecisionsClient(amb=0.99)
    gate_rl = web.request_gate(fake_rl, lm, text)
    assert gate_rl()[0] is None
    assert fake_rl.calls == []


def test_voice_reason_codes_localised_replies_and_prism_audit_dashboard(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from conftest import WAV

    store = auth.AuthStore(tmp_path / "reasons.db")
    store.set_pin("Demo Lineman", "111222")
    store.set_pin("Demo Operator", "333444")
    monkeypatch.setattr(web, "store", store)
    monkeypatch.setenv("EXTRACTION", "on")
    monkeypatch.setenv("LC_PRISM_ENABLED", "on")
    monkeypatch.setenv("RATE_PRISM_PER_MIN", "20")
    web.limiter.hits.clear()
    lm_h = {"Authorization": "Bearer " + store.login("Demo Lineman", "111222")["token"]}
    op_h = {"Authorization": "Bearer " + store.login("Demo Operator", "333444")["token"]}
    http = TestClient(web.app)

    def make_provider(transcript, amb=0.05, neg=0.05):
        return NS(
            speech_to_text=NS(transcribe=lambda **k: NS(transcript=transcript)),
            text_to_speech=NS(convert=lambda **k: NS(audios=["U1RZ"])),
            chat=NS(completions_v2=lambda **k: reply(json.dumps(GOOD))),
            decisions=NS(create=lambda **k: NS(
                model="sarvam-prism",
                answers={"ambiguous": NS(noul=amb), "negation_or_cancel": NS(noul=neg)},
                usage=NS(input_tokens=10, output_tokens=0),
            )),
        )

    # 1. Negation Telugu with clear feeder/pole -> NEGATION_OR_CANCEL + Telugu negation reply.
    monkeypatch.setattr(web, "client", lambda: make_provider("Feeder 2 pole 5 ki LC vaddu"))
    r_neg_te = http.post("/voice", headers=lm_h, data={"language_code": "te-IN"}, files={"audio": ("a.wav", WAV, "audio/wav")})
    assert r_neg_te.status_code == 200
    b1 = r_neg_te.json()
    assert b1["state"] == "IDLE"
    assert b1["reason_code"] == "NEGATION_OR_CANCEL"
    assert "అవసరం లేదు" in b1["reply"]
    assert "ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా" not in b1["reply"]

    # 2. Negation Hindi with clear feeder/pole -> NEGATION_OR_CANCEL + Hindi negation reply.
    monkeypatch.setattr(web, "client", lambda: make_provider("Feeder 2 pole 5 ke liye LC nahi chahiye"))
    r_neg_hi = http.post("/voice", headers=lm_h, data={"language_code": "hi-IN"}, files={"audio": ("b.wav", WAV, "audio/wav")})
    assert r_neg_hi.status_code == 200
    b2 = r_neg_hi.json()
    assert b2["state"] == "IDLE"
    assert b2["reason_code"] == "NEGATION_OR_CANCEL"
    assert "नहीं चाहिए" in b2["reply"]
    assert "कृपया फीडर और पोल नंबर" not in b2["reply"]

    # 3. Ambiguous missing feeder/pole -> AMBIGUOUS_OR_MISSING + ask-clearly reply.
    monkeypatch.setattr(web, "client", lambda: make_provider("LC kavali"))
    r_amb = http.post("/voice", headers=lm_h, data={"language_code": "te-IN"}, files={"audio": ("c.wav", WAV, "audio/wav")})
    b3 = r_amb.json()
    assert b3["state"] == "IDLE"
    assert b3["reason_code"] == "AMBIGUOUS_OR_MISSING"
    assert "ఫీడర్ మరియు పోల్ నంబర్ స్పష్టంగా" in b3["reply"]

    # 4. Silence / empty speech -> UNCLEAR_OR_SILENCE.
    monkeypatch.setattr(web, "client", lambda: make_provider(""))
    r_sil = http.post("/voice", headers=lm_h, data={"language_code": "hi-IN"}, files={"audio": ("d.wav", WAV, "audio/wav")})
    b4 = r_sil.json()
    assert b4["state"] == "IDLE"
    assert b4["reason_code"] == "UNCLEAR_OR_SILENCE"

    # 5. Prism negation block (paraphrase missed by rules/105B) -> NEGATION_OR_CANCEL + Prism audit row.
    monkeypatch.setattr(web, "client", lambda: make_provider("Feeder 2 pole 5 ki LC kavali", amb=0.1, neg=0.92))
    r_pn = http.post("/voice", headers=lm_h, data={"language_code": "te-IN"}, files={"audio": ("e.wav", WAV, "audio/wav")})
    b5 = r_pn.json()
    assert b5["state"] == "IDLE"
    assert b5["reason_code"] == "NEGATION_OR_CANCEL"
    assert b5["prism_status"] == "negation_blocked"
    assert "అవసరం లేదు" in b5["reply"]

    # 6. Clear Telugu request -> READBACK + prism_status == 'clear' + visible in /dashboard & /api/operator/audit.
    monkeypatch.setattr(web, "client", lambda: make_provider("Feeder number 2 pole 5 ki LC kavali", amb=0.08, neg=0.05))
    r_ok = http.post("/voice", headers=lm_h, data={"language_code": "te-IN"}, files={"audio": ("f.wav", WAV, "audio/wav")})
    b6 = r_ok.json()
    assert b6["state"] == "READBACK"
    assert b6["reason_code"] is None
    assert b6["prism_status"] == "clear"

    dash = http.get("/dashboard", headers=op_h).json()
    assert dash["prism_enabled"] is True
    assert dash["latest_prism"]["verdict"] == "clear"
    assert dash["latest_prism"]["amb_band"] == "low"
    assert dash["latest_prism"]["neg_band"] == "low"

    audit = http.get("/api/operator/audit?action=prism_check", headers=op_h).json()
    assert len(audit["items"]) == 2
    assert "not_stored" in audit["items"][0]["detail"]
    assert "Feeder number 2" not in audit["items"][0]["detail"]
