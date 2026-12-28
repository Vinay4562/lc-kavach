"""Regression tests for read-only status-query answers and complete en-IN voice support."""
import base64
import io
import wave
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

import app as web
import auth
import personality
import rules
import store as store_mod

PINS = {
    "Demo Lineman": "111222",
    "Demo Operator": "333444",
    "Ramesh": "555666",
    "Suresh": "777888",
    "Mahesh": "999000",
}
ASK = "feeder number 2 pole 5 ki LC kavali"


def _wav_bytes() -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * 1600)
    return buf.getvalue()


class _FakeSarvam:
    def __init__(self, transcripts):
        self.transcripts = list(transcripts)
        self.stt_calls = []
        self.tts_calls = []
        self.speech_to_text = SimpleNamespace(transcribe=self._transcribe)
        self.text_to_speech = SimpleNamespace(convert=self._convert)

    def _transcribe(self, **kwargs):
        self.stt_calls.append(kwargs)
        text = self.transcripts.pop(0) if self.transcripts else ""
        return SimpleNamespace(transcript=text)

    def _convert(self, **kwargs):
        self.tts_calls.append(kwargs)
        return SimpleNamespace(audios=[base64.b64encode(b"RIFFfakewav").decode()])


@pytest.fixture
def env(tmp_path, monkeypatch):
    s = auth.AuthStore(tmp_path / "sq.db")
    for name, pin in PINS.items():
        s.set_pin(name, pin)
    monkeypatch.setattr(web, "store", s)
    monkeypatch.setenv("EXTRACTION", "off")
    monkeypatch.setenv("LC_PRISM_ENABLED", "off")
    http = TestClient(web.app)

    def tok(name):
        return s.login(name, PINS[name])["token"]

    return s, http, tok


def _advance_to(s, tok, target_state):
    lm = tok("Demo Lineman")
    op = tok("Demo Operator")
    if target_state == "IDLE":
        return
    s.voice_as(lm, ASK)
    if target_state == "READBACK":
        return
    s.voice_as(lm, "feeder 2 pole 5")
    if target_state == "APPROVAL":
        return
    assert s.decide_as(op, "approve") is True
    if target_state == "ACTIVE":
        return
    s.voice_as(lm, "LC return")
    if target_state == "RETURNING":
        return
    s.clear_as(tok("Ramesh"))
    s.clear_as(tok("Suresh"))
    s.clear_as(tok("Mahesh"))
    assert s.status()["state"] == "RETURNED"


def _last_event(s):
    db = s._connect()
    try:
        return db.execute(
            "SELECT action, transcript, from_state, to_state, detail FROM events ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        db.close()


# ---------------------------------------------------------------------------
# 1. Exact owner test failures (Telugu / Saaras 'LCI' / return-policy)
# ---------------------------------------------------------------------------

def test_owner_case_active_can_i_work_and_approved(env):
    s, _, tok = env
    _advance_to(s, tok, "ACTIVE")
    lm = tok("Demo Lineman")
    heard = "నేను ఇప్పుడు work చేసుకోవచ్చా? LC request approve అయిందా?"
    reply, after = s.voice_as(lm, heard, language_code="te-IN")
    assert after == "ACTIVE"
    assert s.status()["state"] == "ACTIVE"
    assert "అవును సార్" in reply
    assert "ACTIVE" in reply
    assert "Mango (Feeder #2)" in reply and "5" in reply
    assert "టెస్టింగ్" in reply and "ఎర్తింగ్" in reply
    ev = _last_event(s)
    assert ev[0] == "status_query" and ev[1] is None and "content=not_stored" in (ev[4] or "")


def test_owner_case_returning_lci_return_ayinda_names_and_privacy(env):
    s, _, tok = env
    _advance_to(s, tok, "RETURNING")
    s.clear_as(tok("Ramesh"))

    # Lineman sees aggregate 1/3 plus exact pending crew names.
    lm_reply, lm_state = s.voice_as(tok("Demo Lineman"), "LCI return అయిందా?", language_code="te-IN")
    assert lm_state == "RETURNING"
    assert "1/3" in lm_reply
    assert "Mahesh" in lm_reply and "Suresh" in lm_reply
    assert "Ramesh" not in lm_reply
    assert "ఇంకా రిటర్న్ కాలేదు" in lm_reply

    # Crew member sees aggregate 1/3 + own status ONLY — NO other crew names leaked.
    cr_reply, cr_state = s.voice_as(tok("Suresh"), "LCI return అయిందా?", language_code="te-IN")
    assert cr_state == "RETURNING"
    assert "1/3" in cr_reply
    assert "మీ నిర్ధారణ ఇంకా పెండింగ్" in cr_reply
    for other in ("Ramesh", "Mahesh"):
        assert other not in cr_reply

    # Confirmed crew member gets "already recorded" without leaking peers.
    r_reply, _ = s.voice_as(tok("Ramesh"), "LCI return అయిందా?", language_code="te-IN")
    assert "1/3" in r_reply and "మీ నిర్ధారణ నమోదైంది" in r_reply
    for other in ("Suresh", "Mahesh"):
        assert other not in r_reply

    # Crew progress untouched by status queries.
    assert s.status()["cleared"] == ["Ramesh"]


def test_owner_case_returned_policy_guidance(env):
    s, _, tok = env
    _advance_to(s, tok, "RETURNED")
    reply, after = s.voice_as(tok("Demo Lineman"), "work నడుస్తున్నప్పుడు LC return చేయొచ్చా?", language_code="te-IN")
    assert after == "RETURNED"
    assert "కాదు సార్" in reply
    assert "రిటర్న్ చేయకూడదు" in reply
    assert "పర్మిట్ #1" in reply and "రిటర్న్ అయింది" in reply
    assert "కొనసాగించవద్దు" in reply
    ev = _last_event(s)
    assert ev[0] == "status_query" and ev[1] is None and "kind=return_policy" in (ev[4] or "")


# ---------------------------------------------------------------------------
# 2. All 6 states x 3 languages x codemix/script variants
# ---------------------------------------------------------------------------

STATES = ("IDLE", "READBACK", "APPROVAL", "ACTIVE", "RETURNING", "RETURNED")
LANGS = ("te-IN", "hi-IN", "en-IN")

YES_PREFIX = {"te-IN": "అవును సార్", "hi-IN": "हाँ सर", "en-IN": "Yes,"}
NO_PREFIX = {"te-IN": "కాదు సార్", "hi-IN": "नहीं सर", "en-IN": "No —"}


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("lang", LANGS)
def test_can_i_work_yes_only_in_active(env, state, lang):
    s, _, tok = env
    _advance_to(s, tok, state)
    phrases = {
        "te-IN": "work chesukovacha",
        "hi-IN": "kaam shuru kar sakta hoon",
        "en-IN": "can I start work",
    }
    before_status = s.status()
    reply, after = s.voice_as(tok("Demo Lineman"), phrases[lang], language_code=lang)
    assert after == state
    assert s.status() == before_status
    if state == "ACTIVE":
        # Checkpoint 4 safety-before-YES wording places testing/earthing/official procedure
        # before "then yes," so match case-insensitively while preserving NO exclusion.
        assert YES_PREFIX[lang].lower() in reply.lower()
        assert NO_PREFIX[lang] not in reply
    else:
        assert NO_PREFIX[lang] in reply
        assert YES_PREFIX[lang] not in reply


@pytest.mark.parametrize("lang", LANGS)
@pytest.mark.parametrize("phrase", [
    "approve ayinda",
    "work chesukovacha",
    "start cheyacha",
    "LC status enti",
    "return ayinda",
    "crew confirm ayyara",
    "inka evaru pending",
    "permit unda",
    "kab approve hoga",
    "kaam shuru kar sakta",
    "status kya hai",
    "can I start work",
    "is LC approved",
    "has LC returned",
    "who is pending",
])
def test_all_documented_status_phrases_classified_and_readonly(env, lang, phrase):
    kind = rules.classify_status_query(phrase, "RETURNING", list(rules.CREW))
    assert kind in ("return_policy", "can_i_work", "who_pending", "status"), phrase

    s, _, tok = env
    _advance_to(s, tok, "RETURNING")
    s.clear_as(tok("Ramesh"))
    before = s.status()
    reply, after = s.voice_as(tok("Demo Lineman"), phrase, language_code=lang)
    assert after == "RETURNING"
    assert s.status() == before
    assert reply and len(reply) > 15
    ev = _last_event(s)
    assert ev[0] == "status_query" and ev[1] is None and "content=not_stored" in (ev[4] or "")


@pytest.mark.parametrize("lang", LANGS)
def test_status_answer_all_states_never_mutates_state(env, lang):
    s, _, tok = env
    query = {"te-IN": "LC status enti?", "hi-IN": "status kya hai", "en-IN": "LC status"}[lang]
    for state in STATES:
        if state != "IDLE":
            # Fresh DB per state check is avoided by walking sequentially.
            if state == "READBACK":
                s.voice_as(tok("Demo Lineman"), ASK)
            elif state == "APPROVAL":
                s.voice_as(tok("Demo Lineman"), "feeder 2 pole 5")
            elif state == "ACTIVE":
                assert s.decide_as(tok("Demo Operator"), "approve") is True
            elif state == "RETURNING":
                s.voice_as(tok("Demo Lineman"), "LC return")
            elif state == "RETURNED":
                s.clear_as(tok("Ramesh"))
                s.clear_as(tok("Suresh"))
                s.clear_as(tok("Mahesh"))
        before = s.status()
        assert before["state"] == state
        reply, after = s.voice_as(tok("Demo Lineman"), query, language_code=lang)
        assert after == state
        assert s.status() == before
        assert reply.strip()
        if state != "IDLE":
            assert "#1" in reply


def test_status_query_does_not_increment_refusal_escalation(env):
    s, _, tok = env
    lm = tok("Demo Lineman")
    for _ in range(5):
        s.voice_as(lm, "LC status enti?", language_code="en-IN")
    # Next small-talk refusal must still be warm/level-1, not escalated level-5 firm.
    refusal, _ = s.voice_as(lm, "tell me a joke", language_code="en-IN")
    assert refusal != personality.REFUSAL_FIRM["en-IN"]


def test_terminal_states_say_no_for_can_i_work():
    for st in ("REJECTED", "MISMATCH", "CANCELLED"):
        for lang in LANGS:
            out = personality.status_answer("can_i_work", st, lang, {"id": 9, "feeder_id": 2, "section": 5})
            assert NO_PREFIX[lang] in out and st in out


# ---------------------------------------------------------------------------
# 3. Safety guards remain intact (crew questions & negations fail closed)
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("speaker,phrase", [
    ("Ramesh", "Ramesh clear ayyada?"),
    ("Suresh", "Suresh clear ayyinda?"),
    ("Mahesh", "Mahesh, clear?"),
    ("Ramesh", "రమేష్ క్లియర్ అయ్యిందా?"),
    ("Ramesh", "Ramesh clear?"),
])
def test_crew_confirmation_questions_stay_blocked_not_status(env, speaker, phrase):
    assert rules.classify_status_query(phrase, "RETURNING", list(rules.CREW)) is None
    s, _, tok = env
    _advance_to(s, tok, "RETURNING")
    s.voice_as(tok(speaker), phrase, language_code="te-IN")
    assert s.status()["state"] == "RETURNING"
    assert s.status()["cleared"] == []
    ev = _last_event(s)
    assert ev[0] == "blocked"
    assert rules.blocked_reason_code(ev[0], phrase, "RETURNING", "RETURNING") == "QUESTION_NOT_CONFIRMATION"


def test_cross_account_crew_question_rejected_403(env):
    s, _, tok = env
    _advance_to(s, tok, "RETURNING")
    with pytest.raises(auth.AuthError) as exc:
        s.voice_as(tok("Ramesh"), "Suresh clear ayyinda?", language_code="te-IN")
    assert exc.value.status == 403
    assert s.status()["cleared"] == []


@pytest.mark.parametrize("state,phrase,expected_reason", [
    ("IDLE", "Feeder 2 pole 5 ki LC vaddu", "NEGATION_OR_CANCEL"),
    ("IDLE", "Feeder 2 pole 5 ke liye LC nahi chahiye", "NEGATION_OR_CANCEL"),
    ("ACTIVE", "close చేయొద్దు", "NEGATION_OR_CANCEL"),
    ("ACTIVE", "LC return చేయవద్దు", "NEGATION_OR_CANCEL"),
    ("RETURNING", "Ramesh clear kaaledu", "NEGATION_OR_CANCEL"),
    ("RETURNING", "Ramesh clear nahi hua।", "NEGATION_OR_CANCEL"),
])
def test_negations_never_classified_as_status_and_fail_closed(env, state, phrase, expected_reason):
    assert rules.classify_status_query(phrase, state, list(rules.CREW)) is None
    s, _, tok = env
    _advance_to(s, tok, state)
    before = s.status()
    s.voice_as(tok("Demo Lineman") if state != "RETURNING" else tok("Ramesh"), phrase, language_code="te-IN")
    assert s.status() == before
    ev = _last_event(s)
    assert ev[0] == "blocked"
    assert rules.blocked_reason_code(ev[0], phrase, state, state) == expected_reason


# ---------------------------------------------------------------------------
# 4. Full mocked English (en-IN) /voice pipeline & language switching safety
# ---------------------------------------------------------------------------

def test_english_voice_pipeline_end_to_end_and_mid_workflow_switch(env, monkeypatch):
    s, http, tok = env
    fake = _FakeSarvam([
        "who are you",
        "tell me a joke",
        "Feeder 2 pole 5 LC please",
        "Feeder 2 pole 5",
        "can I start work",
        "Feeder 2 pole 5 LC vaddu",
        "LC status",
        "LC return",
        "Ramesh clear",
        "Suresh clear",
        "Mahesh clear",
    ])
    monkeypatch.setattr(web, "client", lambda: fake)
    lm_hdr = {"Authorization": "Bearer " + tok("Demo Lineman")}
    op_tok = tok("Demo Operator")
    wav = _wav_bytes()

    def post_voice(hdr, lang="en-IN"):
        r = http.post(
            "/voice",
            headers=hdr,
            files={"audio": ("speech.wav", wav, "audio/wav")},
            data={"language_code": lang},
        )
        assert r.status_code == 200, r.text
        return r.json()

    # Identity & off-topic refusal in English
    j = post_voice(lm_hdr, "en-IN")
    assert j["response_kind"] == "identity" and "LC Kavach" in j["reply"]
    j = post_voice(lm_hdr, "en-IN")
    assert j["response_kind"] == "off_topic_refusal" and "sorry" in j["reply"].lower()

    # Request + read-back confirmation (en-IN)
    j = post_voice(lm_hdr, "en-IN")
    assert j["state"] == "READBACK" and "Feeder 2" in j["reply"]
    j = post_voice(lm_hdr, "en-IN")
    assert j["state"] == "APPROVAL" and j["response_kind"] == "readback_ok"

    # Can I work? during APPROVAL -> NO (en-IN)
    j = post_voice(lm_hdr, "en-IN")
    assert j["response_kind"] == "status_query" and j["state"] == "APPROVAL" and "No —" in j["reply"]

    # Operator approves -> ACTIVE
    assert s.decide_as(op_tok, "approve") is True

    # Negation blocked (sorry with reason) in en-IN
    j = post_voice(lm_hdr, "en-IN")
    assert j["state"] == "ACTIVE" and j["reason_code"] == "NEGATION_OR_CANCEL"

    # Switch mid-workflow to Hindi for a read-only status query: state stays ACTIVE!
    j = post_voice(lm_hdr, "hi-IN")
    assert j["response_kind"] == "status_query" and j["state"] == "ACTIVE" and "स्वीकृत" in j["reply"]

    # Return + crew confirmations in en-IN -> returned_well_done
    j = post_voice(lm_hdr, "en-IN")
    assert j["state"] == "RETURNING"
    for name in ("Ramesh", "Suresh"):
        j = post_voice({"Authorization": "Bearer " + tok(name)}, "en-IN")
        assert j["state"] == "RETURNING"
    j = post_voice({"Authorization": "Bearer " + tok("Mahesh")}, "en-IN")
    assert j["state"] == "RETURNED" and j["response_kind"] == "returned_well_done"
    assert "Well done!" in j["reply"]

    # Verify Saaras & Bulbul received en-IN and simran_en_customer on English calls
    en_stt = [c for c in fake.stt_calls if c.get("language_code") == "en-IN"]
    en_tts = [c for c in fake.tts_calls if c.get("language_code") == "en-IN"]
    assert len(en_stt) == 10 and all(c.get("mode") == "codemix" for c in en_stt)
    assert len(en_tts) == 10 and all(c.get("speaker") == "simran_en_customer" for c in en_tts)
    # And the single Hindi mid-workflow status call used hi-IN + aparna_hi_customer
    hi_tts = [c for c in fake.tts_calls if c.get("language_code") == "hi-IN"]
    assert len(hi_tts) == 1 and hi_tts[0].get("speaker") == "aparna_hi_customer"


def test_voice_rejects_unsupported_language_and_skips_gate_on_status_query(env, monkeypatch):
    s, http, tok = env
    lm_hdr = {"Authorization": "Bearer " + tok("Demo Lineman")}
    wav = _wav_bytes()

    bad = http.post(
        "/voice",
        headers=lm_hdr,
        files={"audio": ("speech.wav", wav, "audio/wav")},
        data={"language_code": "xx-XX"},
    )
    assert bad.status_code == 422

    gate_called = []
    monkeypatch.setattr(web, "client", lambda: _FakeSarvam(["can I start work"]))
    monkeypatch.setattr(web, "request_gate", lambda *a, **kw: gate_called.append(True))
    res = http.post(
        "/voice",
        headers=lm_hdr,
        files={"audio": ("speech.wav", wav, "audio/wav")},
        data={"language_code": "en-IN"},
    )
    assert res.status_code == 200
    assert res.json()["response_kind"] == "status_query"
    assert gate_called == []
