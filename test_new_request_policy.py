"""Regression tests for read-only new-LC-request permission questions."""
import pytest

import auth
import personality
import rules

PINS = {
    "Demo Lineman": "111222",
    "Demo Operator": "333444",
    "Ramesh": "555666",
    "Suresh": "777888",
    "Mahesh": "999000",
}
ASK = "feeder number 2 pole 5 ki LC kavali"
LANGS = ("te-IN", "hi-IN", "en-IN")


@pytest.fixture
def env(tmp_path):
    s = auth.AuthStore(tmp_path / "newreq.db")
    for name, pin in PINS.items():
        s.set_pin(name, pin)

    def tok(name):
        return s.login(name, PINS[name])["token"]

    return s, tok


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


def _permit_count(s):
    db = s._connect()
    try:
        return db.execute("SELECT COUNT(*) FROM permits").fetchone()[0]
    finally:
        db.close()


def test_exact_owner_returned_question_gives_guidance_without_creating_permit(env):
    s, tok = env
    _advance_to(s, tok, "RETURNED")
    before_permits = _permit_count(s)
    heard = "ఇప్పుడు నేను కొత్త LC request పెట్టొచ్చా?"
    reply, after = s.voice_as(tok("Demo Lineman"), heard, language_code="te-IN")
    assert after == "RETURNED"
    assert s.status()["state"] == "RETURNED"
    assert _permit_count(s) == before_permits
    assert "అవును సార్" in reply
    assert "పర్మిట్ #1" in reply and "RETURNED" in reply
    assert "పని చేయవద్దు" in reply
    ev = _last_event(s)
    assert ev[0] == "status_query"
    assert ev[1] is None
    assert "kind=new_request_policy" in (ev[4] or "")
    assert "content=not_stored" in (ev[4] or "")


@pytest.mark.parametrize("phrase", [
    "ఇప్పుడు నేను కొత్త LC request పెట్టొచ్చా?",
    "kotha LC request pettoccha",
    "new LC request cheyacha",
    "inko LC adagacha",
    "naya LC request kar sakta",
    "नया LC request कर सकता",
    "dusra permit milega",
    "can I raise new LC",
    "can I request again",
    "another permit",
    "another LC",
])
def test_all_new_request_triggers_classified_and_never_create_permit(env, phrase):
    assert rules.classify_status_query(phrase, "RETURNED", list(rules.CREW)) == "new_request_policy"
    s, tok = env
    _advance_to(s, tok, "RETURNED")
    before_permits = _permit_count(s)
    reply, after = s.voice_as(tok("Demo Lineman"), phrase, language_code="en-IN")
    assert after == "RETURNED"
    assert _permit_count(s) == before_permits
    assert "Yes sir" in reply and "do not work on it" in reply
    ev = _last_event(s)
    assert ev[0] == "status_query" and ev[1] is None and "kind=new_request_policy" in (ev[4] or "")


@pytest.mark.parametrize("state", ("IDLE", "RETURNED", "REJECTED", "CANCELLED", "ACTIVE", "RETURNING", "READBACK", "APPROVAL"))
@pytest.mark.parametrize("lang", LANGS)
def test_new_request_policy_answers_all_states_and_languages(state, lang):
    info = {
        "id": 7,
        "feeder_id": 2,
        "feeder_name": "mango",
        "section": 5,
        "state": state,
        "cleared_count": 1,
        "total_count": 3,
    } if state != "IDLE" else None
    out = personality.status_answer("new_request_policy", state, lang, info)
    assert out.strip()
    if state in ("IDLE", "RETURNED", "REJECTED", "CANCELLED"):
        assert {"te-IN": "అవును సార్", "hi-IN": "हाँ सर", "en-IN": "Yes sir"}[lang] in out
        if state != "IDLE":
            assert "#7" in out
    elif state == "ACTIVE":
        assert {"te-IN": "కాదు సార్", "hi-IN": "नहीं सर", "en-IN": "No sir"}[lang] in out
        assert "ACTIVE" in out and "Mango (Feeder #2)" in out and "5" in out
    elif state == "RETURNING":
        assert "1/3" in out and "#7" in out
    else:  # READBACK / APPROVAL
        assert state in out and "#7" in out
        assert {"te-IN": "డూప్లికేట్", "hi-IN": "डुप्लीकेट", "en-IN": "duplicate"}[lang] in out


@pytest.mark.parametrize("state", ("IDLE", "READBACK", "APPROVAL", "ACTIVE", "RETURNING", "RETURNED"))
@pytest.mark.parametrize("lang", LANGS)
def test_store_new_request_question_never_mutates_state(env, state, lang):
    s, tok = env
    _advance_to(s, tok, state)
    if state == "RETURNING":
        s.clear_as(tok("Ramesh"))
    before_status = s.status()
    before_permits = _permit_count(s)
    phrase = {
        "te-IN": "kotha LC request pettoccha",
        "hi-IN": "naya LC request kar sakta",
        "en-IN": "can I raise new LC",
    }[lang]
    reply, after = s.voice_as(tok("Demo Lineman"), phrase, language_code=lang)
    assert after == state
    assert s.status() == before_status
    assert _permit_count(s) == before_permits
    if state == "RETURNING":
        assert "1/3" in reply
    ev = _last_event(s)
    assert ev[0] == "status_query" and ev[1] is None and "kind=new_request_policy" in (ev[4] or "")


@pytest.mark.parametrize("phrase", [
    "kotha LC vaddu",
    "కొత్త LC వద్దు",
    "naya LC nahi chahiye",
    "don't raise another permit",
])
def test_negated_new_request_stays_blocked(env, phrase):
    assert rules.classify_status_query(phrase, "IDLE", list(rules.CREW)) is None
    s, tok = env
    before_permits = _permit_count(s)
    s.voice_as(tok("Demo Lineman"), phrase, language_code="te-IN")
    assert s.status()["state"] == "IDLE"
    assert _permit_count(s) == before_permits
    ev = _last_event(s)
    assert ev[0] == "blocked"
    assert rules.blocked_reason_code(ev[0], phrase, "IDLE", "IDLE") == "NEGATION_OR_CANCEL"


def test_real_new_lc_request_still_enters_readback_and_crew_q_stays_blocked(env):
    s, tok = env
    # Actual request mentioning "new"/"kotha" with feeder/pole still creates READBACK normally.
    assert rules.classify_status_query("Feeder 2 pole 5 ki kotha LC kavali", "IDLE", list(rules.CREW)) is None
    assert rules.classify_status_query("Feeder 2 pole 5 another permit kavali", "IDLE", list(rules.CREW)) is None
    _, after = s.voice_as(tok("Demo Lineman"), "Feeder 2 pole 5 ki kotha LC kavali", language_code="te-IN")
    assert after == "READBACK"

    # Crew-confirmation question stays blocked as QUESTION_NOT_CONFIRMATION.
    s.voice_as(tok("Demo Lineman"), "feeder 2 pole 5")
    assert s.decide_as(tok("Demo Operator"), "approve") is True
    s.voice_as(tok("Demo Lineman"), "LC return")
    q = "Ramesh clear ayyada?"
    assert rules.classify_status_query(q, "RETURNING", list(rules.CREW)) is None
    s.voice_as(tok("Ramesh"), q, language_code="te-IN")
    assert s.status()["cleared"] == []
    ev = _last_event(s)
    assert ev[0] == "blocked"
    assert rules.blocked_reason_code(ev[0], q, "RETURNING", "RETURNING") == "QUESTION_NOT_CONFIRMATION"
