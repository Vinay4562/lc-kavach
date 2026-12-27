"""Regression tests for positive-only crew-clear confirmations, punctuation negation, and return phrases."""
import pytest

import auth
from rules import blocked_reason_code, decide, handle


def returning():
    return {"state": "RETURNING", "cleared": [], "feeder": 2, "section": 5}


def active_permit():
    return {"state": "ACTIVE", "feeder": 2, "section": 5}


def readback():
    return {"state": "READBACK", "feeder": 2, "section": 5}


@pytest.mark.parametrize("text", [
    "Ramesh clear kaaledu",
    "Ramesh inka clear avvaledu",
    "Ramesh clear అవ్వలేదు",
    "Ramesh clear కాలేదు",
    "Ramesh clear ayyada",
    "Ramesh clear ayyinda",
    "Ramesh clear कब",
    "Ramesh will clear later",
    "Ramesh क्लियर नहीं।",
    "Ramesh क्लियर नहीं॥",
    "is Ramesh clear",
    "Ramesh is clear",
    "Ramesh maybe clear",
    "if Ramesh clear",
    "Ramesh don't clear",
    "Ramesh isn't clear",
    "Ramesh clear and Suresh clear",
    "Mahesh, clear?",
])
def test_non_confirmations_are_never_recorded_for_wrong_or_ambiguous_text(text):
    session = returning()
    handle(session, text)
    assert session["cleared"] == []
    assert session["state"] == "RETURNING"


@pytest.mark.parametrize("text", [
    "Ramesh clear.",
    "రమేష్ clear",
    "నేను Ramesh clear",
    "Ramesh clear ayyanu",
    "I am Ramesh, clear",
    "Ramesh clear now",
    "रमेश क्लियर।",
    "मैं रमेश क्लियर हूँ।",
    "रमेश क्लियर हो गया",
])
def test_plain_positive_confirmation_still_works(text):
    session = returning()
    handle(session, text)
    assert session["cleared"] == ["Ramesh"]
    assert session["state"] == "RETURNING"


@pytest.mark.parametrize("text", [
    "Feeder 2 pole 5 LC नहीं।",
    "Feeder 2 pole 5 LC नहीं॥",
    "Feeder 2 pole 5 LC avvaledu",
    "Feeder 2 pole 5 LC kaaledu",
    "Feeder 2 pole 5 don't give LC",
    "Feeder 2 pole 5 LC kavala",
    "Feeder 2 pole 5 LC hai kya",
    "Feeder 2 pole 5 LC kab",
    "LC vapas ichestunna",
    "తిరిగి ఇస్తున్నాను",
    "close cheyandi",
])
def test_idle_negation_question_or_return_creates_nothing(text):
    session = {}
    handle(session, text)
    assert session == {}


@pytest.mark.parametrize("text", [
    "Feeder 2 pole 5 नहीं।",
    "Feeder 2 pole 5 avvaledu",
    "Feeder 2 pole 5 kaaledu",
    "Feeder 2 pole 5?",
    "Feeder 2 pole 5 kya",
    "Feeder 2 pole 5 close cheyandi",
    "Feeder 2 pole 5 LC vapas ichestunna",
    "Feeder 2 pole 5 తిరిగి ఇస్తున్నాను",
])
def test_readback_negation_question_or_return_fails_closed(text):
    session = readback()
    handle(session, text)
    assert session == {}


@pytest.mark.parametrize("text", [
    "LC return",
    "LC vapas ichestunna",
    "తిరిగి ఇస్తున్నాను",
    "close cheyandi",
    "Close చేయండి.",
    "క్లోజ్ చేయండి",
    "వాపస్ ఇస్తున్నాను",
    "వాపసు ఇస్తున్నాను",
    "వాపస్ ఇచ్చేస్తున్నా",
    "తిరిగి ఇచ్చేస్తున్నా",
    "రిటర్న్ చేయండి",
    "Return చేయండి.",
    "LC వాపస్",
    "LC వాపసు",
    "LC रिटर्न",
    "बंद करो",
])
def test_active_state_guarded_return_phrases_start_returning(text):
    session = active_permit()
    handle(session, text)
    assert session["state"] == "RETURNING"
    assert session["cleared"] == []


@pytest.mark.parametrize("text", [
    "LC vapas ivvadu",
    "close cheyoddu",
    "close చేయొద్దు",
    "close చేయవద్దు",
    "close చేయకండి",
    "వాపస్ ఇవ్వద్దు",
    "వాపసు ఇవ్వకండి",
    "రిటర్న్ చేయొద్దు",
    "don't close cheyandi",
    "LC return नहीं।",
    "LC return नही",
    "LC return kaaledu",
    "LC return kab",
    "close",
    "క్లోజ్",
    "చేయండి",
    "ఇస్తున్నాను",
    "తిరిగి",
    "करो",
    "बंद",
    "close cheyandi?",
    "Close చేయండి?",
])
def test_active_negated_question_or_partial_return_stays_active(text):
    session = active_permit()
    handle(session, text)
    assert session["state"] == "ACTIVE"


def test_active_unrecognized_utterance_does_not_report_missing_feeder():
    assert blocked_reason_code("blocked", "hello testing", "ACTIVE", "ACTIVE", "te-IN") == "UNCLEAR_OR_SILENCE"


@pytest.mark.parametrize("text", [
    "Close చేయండి.",
    "క్లోజ్ చేయండి",
    "వాపస్ ఇస్తున్నాను",
    "వాపసు ఇస్తున్నాను",
    "రిటర్న్ చేయండి",
    "बंद करो",
])
def test_script_return_phrases_never_create_lc_in_idle_or_confirm_readback(text):
    s_idle = {}
    handle(s_idle, f"Feeder 2 pole 5 {text}")
    assert s_idle == {}

    s_rb = readback()
    handle(s_rb, f"Feeder 2 pole 5 {text}")
    assert s_rb == {}


@pytest.mark.parametrize("text", [
    "రమేష్ క్లియర్ అయ్యింది",
    "రమేష్ clear ayyindi",
    "Ramesh clear.",
])
def test_script_positive_variants_confirm_crew(text):
    s = returning()
    handle(s, text)
    assert s["cleared"] == ["Ramesh"]


@pytest.mark.parametrize("text", [
    "Ramesh clear అయ్యిందా",
    "Ramesh clear ఏంటి",
    "Ramesh clear eppudu",
    "Ramesh क्लियर नही",
    "Feeder 2 pole 5 LC చేయవద్దు",
    "Feeder 2 pole 5 LC नही",
])
def test_script_negation_and_question_variants_fail_closed(text):
    if "Ramesh" in text:
        s = returning()
        handle(s, text)
        assert s["cleared"] == []
    else:
        s = {}
        handle(s, text)
        assert s == {}


def test_readback_script_feeder_and_number_variants():
    s = {}
    handle(s, "Feeder 2 pole 5 ki LC kavali")
    handle(s, "ఫిడర్ 2 పోల్ ఫైవ్")
    assert s["state"] == "APPROVAL"

    s_hi = {}
    handle(s_hi, "मैंगो पोल 5 LC चाहिए")
    assert s_hi == {"state": "READBACK", "feeder": 2, "section": 5}


def test_localised_blocked_reason_codes_and_replies_in_returning():
    s_neg_te = returning()
    r_neg_te = handle(s_neg_te, "Ramesh clear అవ్వలేదు", language_code="te-IN")
    assert "కాలేదు" in r_neg_te and s_neg_te["cleared"] == []
    assert blocked_reason_code("blocked", "Ramesh clear అవ్వలేదు", "RETURNING", "RETURNING", "te-IN") == "NEGATION_OR_CANCEL"

    s_neg_hi = returning()
    r_neg_hi = handle(s_neg_hi, "Ramesh क्लियर नहीं।", language_code="hi-IN")
    assert "नहीं" in r_neg_hi and s_neg_hi["cleared"] == []
    assert blocked_reason_code("blocked", "Ramesh क्लियर नहीं।", "RETURNING", "RETURNING", "hi-IN") == "NEGATION_OR_CANCEL"

    s_q_te = returning()
    r_q_te = handle(s_q_te, "Ramesh clear ayyada", language_code="te-IN")
    assert "ప్రశ్న" in r_q_te and s_q_te["cleared"] == []
    assert blocked_reason_code("blocked", "Ramesh clear ayyada", "RETURNING", "RETURNING", "te-IN") == "QUESTION_NOT_CONFIRMATION"

    s_q_hi = returning()
    r_q_hi = handle(s_q_hi, "Ramesh clear कब", language_code="hi-IN")
    assert "सवाल" in r_q_hi and s_q_hi["cleared"] == []
    assert blocked_reason_code("blocked", "Ramesh clear कब", "RETURNING", "RETURNING", "hi-IN") == "QUESTION_NOT_CONFIRMATION"

    s_unclear = returning()
    r_unclear = handle(s_unclear, "Ramesh will clear later", language_code="te-IN")
    assert "స్పష్టంగా" in r_unclear and s_unclear["cleared"] == []
    assert blocked_reason_code("blocked", "Ramesh will clear later", "RETURNING", "RETURNING", "te-IN") == "UNCLEAR_OR_SILENCE"


def test_authstore_wrong_crew_and_safe_blocked_audit_category(tmp_path):
    store = auth.AuthStore(tmp_path / "neg.db")
    pins = {
        "Demo Lineman": "111222",
        "Demo Operator": "333444",
        "Ramesh": "555666",
        "Suresh": "777888",
        "Mahesh": "999000",
    }
    for name, pin in pins.items():
        store.set_pin(name, pin)
    lm = store.login("Demo Lineman", pins["Demo Lineman"])["token"]
    op = store.login("Demo Operator", pins["Demo Operator"])["token"]
    rm = store.login("Ramesh", pins["Ramesh"])["token"]
    su = store.login("Suresh", pins["Suresh"])["token"]

    store.voice_as(lm, "feeder 2 pole 5 ki LC kavali")
    store.voice_as(lm, "feeder 2 pole 5")
    assert store.decide_as(op, "approve") is True
    store.voice_as(lm, "LC vapas ichestunna")
    assert store.status()["state"] == "RETURNING"

    # Negated crew confirmation -> blocked, progress unchanged, audit detail stores category only (no transcript).
    store.voice_as(rm, "Ramesh clear kaaledu")
    assert store.status()["cleared"] == []
    store.voice_as(rm, "Ramesh clear ayyada")
    assert store.status()["cleared"] == []
    store.voice_as(rm, "Ramesh क्लियर नहीं।", language_code="hi-IN")
    assert store.status()["cleared"] == []

    # Wrong crew attempting to confirm Ramesh -> 403 denied.
    with pytest.raises(auth.AuthError) as exc:
        store.voice_as(su, "Ramesh clear")
    assert exc.value.status == 403
    assert store.status()["cleared"] == []

    # Plain own confirmation succeeds.
    store.voice_as(rm, "Ramesh clear.")
    assert store.status()["cleared"] == ["Ramesh"]

    db = store._connect()
    try:
        rows = db.execute("SELECT action, detail FROM events WHERE action='blocked' ORDER BY id").fetchall()
    finally:
        db.close()
    details = [d for _, d in rows]
    assert "reason=NEGATION_OR_CANCEL" in details
    assert "reason=QUESTION_NOT_CONFIRMATION" in details
    for d in details:
        assert "kaaledu" not in (d or "")
        assert "ayyada" not in (d or "")
        assert "क्लियर" not in (d or "")
