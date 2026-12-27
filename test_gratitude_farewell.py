"""Regression tests for warm gratitude and farewell replies."""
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
LANGS = ("te-IN", "hi-IN", "en-IN")


@pytest.fixture
def env(tmp_path):
    s = auth.AuthStore(tmp_path / "grat.db")
    for name, pin in PINS.items():
        s.set_pin(name, pin)

    def tok(name):
        return s.login(name, PINS[name])["token"]

    return s, tok


def _last_event(s):
    db = s._connect()
    try:
        return db.execute(
            "SELECT action, transcript, from_state, to_state, detail FROM events ORDER BY id DESC LIMIT 1"
        ).fetchone()
    finally:
        db.close()


def _advance_to(s, tok, target_state):
    lm = tok("Demo Lineman")
    op = tok("Demo Operator")
    if target_state == "IDLE":
        return
    s.voice_as(lm, "feeder number 2 pole 5 ki LC kavali")
    if target_state == "READBACK":
        return
    s.voice_as(lm, "feeder 2 pole 5")
    if target_state == "APPROVAL":
        return
    assert s.decide_as(op, "approve") is True
    if target_state == "ACTIVE":
        return
    s.voice_as(lm, "LC return")


@pytest.mark.parametrize("phrase", [
    "Okay, thank you, bye.",
    "thank you",
    "thanks",
    "dhanyavadalu",
    "ధన్యవాదాలు",
    "shukriya",
    "धन्यवाद",
    "bye",
    "goodbye",
    "vellostanu",
    "వెళ్లొస్తాను",
    "alvida",
    "see you",
    "good night",
    "shubha ratri",
])
@pytest.mark.parametrize("lang", LANGS)
def test_gratitude_farewell_triggers_warm_reply_not_refusal(env, phrase, lang):
    assert rules.classify_personality(phrase) == "gratitude_farewell"
    s, tok = env
    reply, after = s.voice_as(tok("Demo Lineman"), phrase, language_code=lang)
    assert after == "IDLE"
    assert s.status()["state"] == "IDLE"
    assert reply in personality.GRATITUDE_REPLY[lang]
    assert reply != personality.REFUSAL_FIRM[lang]
    ev = _last_event(s)
    assert ev[0] == "personality_gratitude_farewell"
    assert ev[1] is None
    assert "kind=gratitude_farewell" in (ev[4] or "")
    assert "content=not_stored" in (ev[4] or "")


@pytest.mark.parametrize("lang", LANGS)
def test_gratitude_rotation_never_repeats_consecutively(lang):
    tracker = personality.PersonalityTracker()
    seen = [tracker.format_reply("u1", "gratitude_farewell", language_code=lang) for _ in range(6)]
    assert len(set(seen[:3])) == 3
    for a, b in zip(seen, seen[1:]):
        assert a != b


def test_gratitude_state_aware_active_and_returning(env):
    s, tok = env
    _advance_to(s, tok, "ACTIVE")
    for lang, expected in (
        ("en-IN", "Permit is still ACTIVE"),
        ("te-IN", "యాక్టివ్ (ACTIVE)"),
        ("hi-IN", "सक्रिय (ACTIVE)"),
    ):
        reply, st = s.voice_as(tok("Demo Lineman"), "Okay thank you bye", language_code=lang)
        assert st == "ACTIVE" and expected in reply

    s.voice_as(tok("Demo Lineman"), "LC return")
    s.clear_as(tok("Ramesh"))
    for lang, expected in (
        ("en-IN", "1/3"),
        ("te-IN", "1/3"),
        ("hi-IN", "1/3"),
    ):
        reply, st = s.voice_as(tok("Demo Lineman"), "thanks, goodbye", language_code=lang)
        assert st == "RETURNING" and expected in reply
        assert s.status()["cleared"] == ["Ramesh"]
    # Never implies returned
    assert "not returned yet" in s.voice_as(tok("Demo Lineman"), "bye", language_code="en-IN")[0].lower()


def test_gratitude_never_advances_workflow_and_mixed_lc_action_wins(env):
    s, tok = env
    lm = tok("Demo Lineman")
    _advance_to(s, tok, "APPROVAL")
    s.voice_as(lm, "thank you", language_code="en-IN")
    assert s.status()["state"] == "APPROVAL"

    assert s.decide_as(tok("Demo Operator"), "approve") is True
    # Mixed gratitude + real LC return command -> LC action wins!
    assert rules.classify_personality("thank you, LC return cheyandi") is None
    _, after = s.voice_as(lm, "thank you, LC return cheyandi", language_code="te-IN")
    assert after == "RETURNING"
    assert s.status()["state"] == "RETURNING"

    # Negation mixed with thanks still fails closed.
    s.voice_as(tok("Ramesh"), "thanks, Ramesh clear kaaledu", language_code="te-IN")
    assert s.status()["cleared"] == []
    ev = _last_event(s)
    assert ev[0] == "blocked"
    assert rules.blocked_reason_code(ev[0], "thanks, Ramesh clear kaaledu", "RETURNING", "RETURNING") == "NEGATION_OR_CANCEL"
