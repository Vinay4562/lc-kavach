"""Tests for the deterministic voice personality layer (no LLM wording, strict LC safety preserved)."""
from types import SimpleNamespace as NS

import pytest
from fastapi.testclient import TestClient

import app as web
import auth
import personality
from conftest import WAV
from rules import blocked_reason_code, classify_personality, handle


@pytest.mark.parametrize("text,lang", [
    ("who are you", "en-IN"),
    ("who are you?", "en-IN"),
    ("nuvvu evaru", "te-IN"),
    ("meeru evaru", "te-IN"),
    ("nee peru enti", "te-IN"),
    ("em chestavu", "te-IN"),
    ("నువ్వు ఎవరు", "te-IN"),
    ("మీరు ఎవరు", "te-IN"),
    ("tum kaun ho", "hi-IN"),
    ("aap kaun hain", "hi-IN"),
    ("kya karte ho", "hi-IN"),
    ("आप कौन हैं", "hi-IN"),
    ("help", "en-IN"),
    ("sahayam", "te-IN"),
    ("मदद", "hi-IN"),
])
def test_identity_triggers_all_languages_and_repeat_is_short(text, lang):
    tracker = personality.PersonalityTracker()
    s = {}
    first = handle(s, text, language_code=lang, tracker=tracker, user_key="u1")
    assert s == {}
    assert "LC Kavach" in first
    second = handle(s, text, language_code=lang, tracker=tracker, user_key="u1")
    assert s == {}
    assert "LC Kavach" in second
    assert len(second) < len(first)


def test_identity_in_returning_preserves_state_and_appends_crew_reminder():
    tracker = personality.PersonalityTracker()
    s = {"state": "RETURNING", "cleared": ["Ramesh"], "feeder": 2, "section": 5}
    reply_te = handle(s, "nuvvu evaru?", language_code="te-IN", tracker=tracker, user_key="u2")
    assert s["state"] == "RETURNING" and s["cleared"] == ["Ramesh"]
    assert "1/3" in reply_te

    reply_en = handle(s, "who are you?", language_code="en-IN", tracker=tracker, user_key="u3")
    assert s["state"] == "RETURNING" and s["cleared"] == ["Ramesh"]
    assert "1/3" in reply_en


@pytest.mark.parametrize("lang", ["te-IN", "hi-IN", "en-IN"])
def test_refusal_rotation_cycles_all_six_templates_without_consecutive_repeat(lang):
    tracker = personality.PersonalityTracker()
    seen = []
    for _ in range(6):
        seen.append(tracker.format_reply("rot", "off_topic_refusal", language_code=lang))
        tracker.on_lc_action("rot")  # keep streak in full pool to check all 6 unique templates
    assert len(set(seen)) == 6
    for a, b in zip(seen, seen[1:]):
        assert a != b


@pytest.mark.parametrize("lang", ["te-IN", "hi-IN", "en-IN"])
def test_refusal_escalation_and_reset_on_lc_action_or_identity(lang):
    tracker = personality.PersonalityTracker()
    r1 = tracker.format_reply("esc", "off_topic_refusal", language_code=lang)
    r2 = tracker.format_reply("esc", "off_topic_refusal", language_code=lang)
    r3 = tracker.format_reply("esc", "off_topic_refusal", language_code=lang)
    r4 = tracker.format_reply("esc", "off_topic_refusal", language_code=lang)
    r5 = tracker.format_reply("esc", "off_topic_refusal", language_code=lang)
    r6 = tracker.format_reply("esc", "off_topic_refusal", language_code=lang)
    assert r1 != r2
    assert r3 != r4
    assert r5 == r6 == personality.REFUSAL_FIRM[lang]
    assert len(r5) < len(r1)

    # Identity answer resets escalation streak back to warm full templates.
    tracker.format_reply("esc", "identity", language_code=lang)
    after_id = tracker.format_reply("esc", "off_topic_refusal", language_code=lang)
    assert after_id != personality.REFUSAL_FIRM[lang]

    # Push to firm again, then reset via successful LC action.
    for _ in range(5):
        tracker.format_reply("esc", "off_topic_refusal", language_code=lang)
    tracker.on_lc_action("esc")
    after_lc = tracker.format_reply("esc", "off_topic_refusal", language_code=lang)
    assert after_lc != personality.REFUSAL_FIRM[lang]


def test_refusal_includes_state_reminder_in_active_and_returning():
    tracker = personality.PersonalityTracker()
    s_act = {"state": "ACTIVE", "feeder": 2, "section": 5}
    r_act = handle(s_act, "tell me a joke", language_code="en-IN", tracker=tracker, user_key="st")
    assert s_act["state"] == "ACTIVE"
    assert "ACTIVE" in r_act

    s_ret = {"state": "RETURNING", "cleared": ["Ramesh", "Suresh"], "feeder": 2, "section": 5}
    r_ret = handle(s_ret, "what is the weather today", language_code="en-IN", tracker=tracker, user_key="st")
    assert s_ret["state"] == "RETURNING" and s_ret["cleared"] == ["Ramesh", "Suresh"]
    assert "2/3" in r_ret


@pytest.mark.parametrize("text,lang", [
    ("namaste", "hi-IN"),
    ("hello", "en-IN"),
    ("bagunnara", "te-IN"),
    ("నమస్కారం", "te-IN"),
    ("नमस्ते", "hi-IN"),
    ("good morning", "en-IN"),
])
def test_greeting_is_warm_and_not_a_refusal(text, lang):
    tracker = personality.PersonalityTracker()
    s = {}
    out = handle(s, text, language_code=lang, tracker=tracker, user_key="gr")
    assert s == {}
    assert "LC Kavach" in out
    assert out not in personality.REFUSAL_FULL[lang]


@pytest.mark.parametrize("text,lang", [
    ("how do I close the breaker?", "en-IN"),
    ("transformer earthing ela cheyali?", "te-IN"),
    ("ट्रांसफार्मर अर्थिंग कैसे करें?", "hi-IN"),
    ("explain switching procedure", "en-IN"),
])
def test_electrical_howto_redirects_safely_without_instructions(text, lang):
    tracker = personality.PersonalityTracker()
    s = {"state": "ACTIVE", "feeder": 2, "section": 5}
    out = handle(s, text, language_code=lang, tracker=tracker, user_key="el")
    assert s["state"] == "ACTIVE"
    assert any(k in out.lower() for k in ("operator", "ఆపరేటర్", "ऑपरेटर"))


def test_abuse_and_bypass_requests_get_calm_firm_refusal():
    tracker = personality.PersonalityTracker()
    for text in ("you idiot", "skip crew confirmation", "auto approve now"):
        s = {"state": "APPROVAL", "feeder": 2, "section": 5}
        out = handle(s, text, language_code="en-IN", tracker=tracker, user_key="ab")
        assert s["state"] == "APPROVAL"
        assert "never bypass" in out.lower()


def test_congrats_and_encouraging_templates_keep_exact_placeholders():
    en = personality.approval_congrats("Mango (Feeder #2)", 5, "en-IN")
    assert "Congratulations!" in en and "Mango (Feeder #2) Pole 5" in en and "testing and earthing" in en
    te = personality.approval_congrats("Mango (Feeder #2)", 5, "te-IN")
    assert "అభినందనలు!" in te and "Mango (Feeder #2)" in te and "5" in te
    hi = personality.approval_congrats("Mango (Feeder #2)", 5, "hi-IN")
    assert "बधाई हो!" in hi and "Mango (Feeder #2)" in hi and "5" in hi
    assert "Well done!" in personality.returned_well_done("en-IN")
    assert "Good," in personality.readback_encouraging("en-IN") and "do not start work yet" in personality.readback_encouraging("en-IN")
    assert "Permit #7" in personality.returned_operator_message(7, "en-IN")


def test_sorry_templates_cover_every_reason_and_rotate_openers():
    for lang in ("te-IN", "hi-IN", "en-IN"):
        for key in (
            "crew_negation", "crew_duplicate", "question", "negation", "mismatch",
            "missing", "not_request", "wrong_crew", "return_wrong_state",
            "active", "approval", "silence", "crew_unclear", "ambiguous", "blocked", "rejected",
        ):
            r0 = personality.sorry_reply(key, lang, 0, left="Suresh", reason="Safety check")
            r1 = personality.sorry_reply(key, lang, 1, left="Suresh", reason="Safety check")
            assert r0 and r1 and r0 != r1


def test_personality_never_changes_state_in_any_workflow_state():
    states = [
        {},
        {"state": "READBACK", "feeder": 2, "section": 5},
        {"state": "APPROVAL", "feeder": 2, "section": 5},
        {"state": "ACTIVE", "feeder": 2, "section": 5},
        {"state": "RETURNING", "cleared": ["Ramesh"], "feeder": 2, "section": 5},
        {"state": "RETURNED", "cleared": ["Ramesh", "Suresh", "Mahesh"], "feeder": 2, "section": 5},
    ]
    for base in states:
        for text in ("who are you", "namaste", "tell me a joke", "how to isolate breaker"):
            s = dict(base)
            if "cleared" in base:
                s["cleared"] = list(base["cleared"])
            tracker = personality.PersonalityTracker()
            handle(s, text, language_code="en-IN", tracker=tracker, user_key="inv")
            assert s == base


def test_strict_lc_intents_always_win_over_personality_detection():
    assert classify_personality("hello, feeder 2 pole 5 ki LC kavali") is None
    assert classify_personality("Ramesh clear kaaledu") is None
    assert classify_personality("Feeder 2 pole 5 LC vaddu") is None
    assert classify_personality("close cheyandi") is None
    assert classify_personality("Close చేయండి.") is None
    assert classify_personality("who are you") == "identity"
    assert classify_personality("namaste") == "greeting"
    assert classify_personality("what is the weather today") == "off_topic_refusal"
    assert classify_personality("how do I earth a transformer?") == "electrical_redirect"


def test_voice_api_personality_audit_no_transcript_and_celebrate_on_returned(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "pers.db")
    for name, pin in (("Demo Lineman", "111222"), ("Demo Operator", "333444"),
                      ("Ramesh", "555666"), ("Suresh", "777888"), ("Mahesh", "999000")):
        store.set_pin(name, pin)
    lm = store.login("Demo Lineman", "111222")["token"]
    op = store.login("Demo Operator", "333444")["token"]
    rm = store.login("Ramesh", "555666")["token"]
    su = store.login("Suresh", "777888")["token"]
    ma = store.login("Mahesh", "999000")["token"]
    monkeypatch.setattr(web, "store", store)
    monkeypatch.setenv("EXTRACTION", "off")
    http = TestClient(web.app)

    def fake_provider(transcript):
        return NS(
            speech_to_text=NS(transcribe=lambda **k: NS(transcript=transcript)),
            text_to_speech=NS(convert=lambda **k: NS(audios=["U1RZ"])),
        )

    # Identity + greeting + off-topic small talk -> zero state change, zero transcript stored in events.
    for text, lang, expected_kind in [
        ("nuvvu evaru", "te-IN", "identity"),
        ("namaste", "hi-IN", "greeting"),
        ("tell me a cricket joke", "te-IN", "off_topic_refusal"),
    ]:
        monkeypatch.setattr(web, "client", lambda t=text: fake_provider(t))
        res = http.post("/voice", headers={"Authorization": "Bearer " + lm},
                        data={"language_code": lang}, files={"audio": ("a.wav", WAV, "audio/wav")})
        assert res.status_code == 200
        body = res.json()
        assert body["state"] == "IDLE"
        assert body["reason_code"] is None
        assert body["response_kind"] == expected_kind
        assert body["celebrate"] is None

    db = store._connect()
    try:
        pers_rows = db.execute("SELECT action, transcript, detail FROM events WHERE action LIKE 'personality_%'").fetchall()
    finally:
        db.close()
    assert len(pers_rows) == 3
    assert all(tr is None and "not_stored" in det for _, tr, det in pers_rows)

    # Full flow to RETURNED -> last crew confirm returns celebrate='returned' + well-done reply.
    store.voice_as(lm, "feeder 2 pole 5 ki LC kavali")
    store.voice_as(lm, "feeder 2 pole 5")
    assert store.decide_as(op, "approve") is True
    store.voice_as(lm, "LC return")

    # Duplicate confirmation gets distinct reason_code.
    store.voice_as(rm, "Ramesh clear.")
    monkeypatch.setattr(web, "client", lambda: fake_provider("Ramesh clear."))
    dup = http.post("/voice", headers={"Authorization": "Bearer " + rm},
                    data={"language_code": "te-IN"}, files={"audio": ("dup.wav", WAV, "audio/wav")}).json()
    assert dup["reason_code"] == "DUPLICATE_CONFIRMATION"
    assert dup["state"] == "RETURNING"

    store.voice_as(su, "Suresh clear.")
    monkeypatch.setattr(web, "client", lambda: fake_provider("Mahesh clear."))
    fin = http.post("/voice", headers={"Authorization": "Bearer " + ma},
                    data={"language_code": "te-IN"}, files={"audio": ("fin.wav", WAV, "audio/wav")}).json()
    assert fin["state"] == "RETURNED"
    assert fin["response_kind"] == "returned_well_done"
    assert fin["celebrate"] == "returned"
    assert "శభాష్" in fin["reply"]

    # Wrong crew blocked reason helper
    assert blocked_reason_code("denied", "Ramesh clear", "RETURNING", "RETURNING", "te-IN") == "WRONG_CREW"
    assert blocked_reason_code("blocked", "LC return", "APPROVAL", "APPROVAL", "te-IN") == "RETURN_WRONG_STATE"


def test_empty_speech_uses_polite_sorry_reply(tmp_path, monkeypatch):
    store = auth.AuthStore(tmp_path / "sil.db")
    store.set_pin("Demo Lineman", "111222")
    lm = store.login("Demo Lineman", "111222")["token"]
    monkeypatch.setattr(web, "store", store)
    monkeypatch.setattr(web, "client", lambda: NS(
        speech_to_text=NS(transcribe=lambda **k: NS(transcript="")),
        text_to_speech=NS(convert=lambda **k: NS(audios=["U1RZ"])),
    ))
    body = TestClient(web.app).post(
        "/voice", headers={"Authorization": "Bearer " + lm},
        data={"language_code": "hi-IN"}, files={"audio": ("s.wav", WAV, "audio/wav")}
    ).json()
    assert body["reason_code"] == "UNCLEAR_OR_SILENCE"
    assert body["response_kind"] == "blocked_reason"
    assert "सर" in body["reply"]


@pytest.mark.parametrize("text,lang,expected_token", [
    ("how to use this app?", "en-IN", "Steps:"),
    ("How should I use this app?", "en-IN", "Steps:"),
    ("how can I use this app now?", "en-IN", "Steps:"),
    ("how do I use LC Kavach?", "en-IN", "Steps:"),
    ("what is the benefit of this app?", "en-IN", "Steps:"),
    ("how should I proceed?", "en-IN", "Steps:"),
    ("what do you do?", "en-IN", "Steps:"),
    ("how to return LC?", "en-IN", "Steps:"),
    ("app ela vadali?", "te-IN", "విధానం:"),
    ("ee app ni nenu ippudu ye vidhanga use cheyali?", "te-IN", "విధానం:"),
    ("proceed ela avvali?", "te-IN", "విధానం:"),
    ("deeni upayogam enti?", "te-IN", "విధానం:"),
    ("LC ela use cheyali?", "te-IN", "విధానం:"),
    ("ఈ app-ని నేను ఇప్పుడు ఏ విధంగా use చేయాలి?", "te-IN", "విధానం:"),
    ("యాప్ ఎలా వాడాలి?", "te-IN", "విధానం:"),
    ("దీని ఉపయోగం ఏంటి?", "te-IN", "విధానం:"),
    ("LC Kavach kaise use kare?", "hi-IN", "कदम:"),
    ("ab is app ko kaise use karna chahiye?", "hi-IN", "कदम:"),
    ("is app ko kis tarah istemal karein?", "hi-IN", "कदम:"),
    ("aage kaise badhein?", "hi-IN", "कदम:"),
    ("iska kya fayda hai?", "hi-IN", "कदम:"),
    ("यह ऐप कैसे उपयोग करें?", "hi-IN", "कदम:"),
    ("इस ऐप को कैसे इस्तेमाल करना चाहिए?", "hi-IN", "कदम:"),
    ("इसका क्या फायदा है?", "hi-IN", "कदम:"),
])
def test_help_and_usage_phrases_answer_with_steps_in_all_languages(text, lang, expected_token):
    assert classify_personality(text) == "identity"
    tracker = personality.PersonalityTracker()
    s = {}
    reply = handle(s, text, language_code=lang, tracker=tracker, user_key="help_u")
    assert s == {}
    assert "LC Kavach" in reply
    assert expected_token in reply
    # Must never fall into blocked-question or small-talk refusal wording.
    assert "question" not in reply.lower() or "read-back" in reply.lower()


def test_help_intent_preserves_negation_crew_question_electrical_and_explicit_lc():
    # Negation must never route to help/identity.
    assert classify_personality("help vaddu") is None
    assert classify_personality("Feeder 2 pole 5 ki LC vaddu") is None
    # Crew-confirmation question stays blocked (not help).
    assert classify_personality("Ramesh clear ayyada?") is None
    # Explicit LC request with feeder + pole stays on LC workflow (not help).
    assert classify_personality("Feeder 2 pole 5 ki LC kavali") is None
    # Electrical how-to question (incl. AB switch) still redirects to official procedure.
    assert classify_personality("how to isolate breaker?") == "electrical_redirect"
    assert classify_personality("how to operate ab switch?") == "electrical_redirect"
    # Verify explicit request still creates READBACK state cleanly.
    s = {}
    reply = handle(s, "Feeder 2 pole 5 ki LC kavali", language_code="te-IN", tracker=personality.PersonalityTracker(), user_key="lc_u")
    assert s.get("state") == "READBACK"
    assert "5" in reply
