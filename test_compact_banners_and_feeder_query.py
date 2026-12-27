"""Tests for compact expandable status banner system and feeder status voice queries."""
from pathlib import Path

import pytest

import auth
import rules

ROOT = Path(__file__).parent
INDEX_HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
OPERATOR_HTML = (ROOT / "static" / "operator.html").read_text(encoding="utf-8")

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
    s = auth.AuthStore(tmp_path / "feeder_q.db")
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


# ---------------------------------------------------------------------------
# A. Compact expandable banner system (Field + Operator)
# ---------------------------------------------------------------------------

def test_field_compact_slim_bars_and_no_reply_duplication():
    for needle in (
        'class="slim-bar stage-banner tone-idle"',
        'id="stage-banner-toggle"',
        'aria-expanded="false"',
        'aria-controls="stage-banner-detail"',
        'id="stage-banner-summary"',
        'id="stage-banner-chip"',
        'id="stage-banner-dismiss"',
        'id="blocked-banner-toggle"',
        'aria-controls="blocked-banner-detail"',
        'id="blocked-banner-summary"',
        'id="blocked-banner-dismiss"',
        "scheduleStageAutoCollapse()",
        "maybeCollapseStageAfterTts()",
        "8000",
        "dismissable=!p||['IDLE','RETURNED','REJECTED','CANCELLED','MISMATCH'].includes(p.state)",
        "grid-template-rows:0fr",
        "grid-template-rows:1fr",
        ".slim-bar-collapse,.slim-bar-chevron{transition:none!important;animation:none!important}",
        "New LC request allowed",
        "Feeder status answer",
        "Blocked — question, not confirmation",
        "Full spoken reply is shown once in the Reply card below.",
        "min-height:44px",
        "min-width:44px;min-height:44px",
    ):
        assert needle in INDEX_HTML, needle

    # Duplicate message surfaces removed: no global mirror and no personality paragraph block above mic.
    assert 'id="blocked-banner-global"' not in INDEX_HTML
    assert 'id="personality-banner"' not in INDEX_HTML
    # Full spoken reply j.reply must NOT be passed into the top slim bar.
    assert "setBlockedBar({...cfg,detail:'Full spoken reply is shown once in the Reply card below." in INDEX_HTML
    assert "setBlockedBar({tone:'tone-info',chip:'STATUS',summary:statusSummary,detail:'Permit state:" in INDEX_HTML


def test_operator_compact_slim_bars_match_field_system():
    for needle in (
        'id="op-safety-bar"',
        'id="op-safety-toggle"',
        'aria-controls="op-safety-detail"',
        'aria-expanded="false"',
        "Prototype only · Not proof of electrical safety",
        "SYNTHETIC",
        'id="op-status-bar"',
        'id="op-status-toggle"',
        'aria-controls="op-status-detail"',
        'id="op-status-summary"',
        'id="op-status-chip"',
        "grid-template-rows:0fr",
        "prefers-reduced-motion:reduce",
    ):
        assert needle in OPERATOR_HTML, needle


def test_field_banner_summaries_are_concise_and_persistent_when_required():
    for short in (
        "ℹ️ No active permit · Ready",
        "📩 Permit #'+p.id+' · Confirm read-back",
        "⏳ Permit #'+p.id+' · Waiting operator",
        "🟢 Permit #'+p.id+' ACTIVE · '+shortF+' '+pole",
        "⏳ RETURNING · Crew '+p.crew_confirmed+'/'+p.crew_total+' pending",
        "✅ Permit #'+p.id+' RETURNED · Crew '+p.crew_confirmed+'/'+p.crew_total",
        "⛔ Permit #'+p.id+' REJECTED · No LC",
    ):
        assert short in INDEX_HTML, short
    # ACTIVE, RETURNING, READBACK, APPROVAL are NOT in the dismissible set.
    dismiss_line = "const dismissable=!p||['IDLE','RETURNED','REJECTED','CANCELLED','MISMATCH'].includes(p.state);"
    assert dismiss_line in INDEX_HTML


# ---------------------------------------------------------------------------
# B. Feeder status query intent (all triggers, states, unknown, line charge, privacy)
# ---------------------------------------------------------------------------

def test_exact_owner_feeder_2_status_question_te(env):
    s, tok = env
    lm = tok("Demo Lineman")
    op = tok("Demo Operator")
    s.voice_as(lm, "feeder number 2 pole 5 ki LC kavali")
    s.voice_as(lm, "feeder 2 pole 5")
    assert s.decide_as(op, "approve") is True

    heard = "ఇప్పుడు feeder 2 status ఏంటి?"
    assert rules.classify_status_query(heard, "ACTIVE", list(rules.CREW)) == "feeder_status"
    reply, after = s.voice_as(lm, heard, language_code="te-IN")
    assert after == "ACTIVE"
    assert "Mango (Feeder #2)" in reply and "ACTIVE" in reply and "5" in reply
    assert "సింథటిక్ వర్క్‌ఫ్లో స్థితి మాత్రమే" in reply
    ev = _last_event(s)
    assert ev[0] == "status_query" and ev[1] is None
    assert "kind=feeder_status" in (ev[4] or "") and "content=not_stored" in (ev[4] or "")


@pytest.mark.parametrize("phrase", [
    "ఇప్పుడు feeder 2 status ఏంటి?",
    "feeder 2 status enti",
    "Mango feeder status",
    "feeder meeda permit unda",
    "line charge unda",
    "feeder band unda",
    "feeder ki LC unda",
    "feeder status kya hai",
    "is feeder 2 charged",
    "any permit on Mango",
    "feeder 5 status",
])
def test_all_feeder_status_triggers_classified(phrase):
    assert rules.classify_status_query(phrase, "IDLE", list(rules.CREW)) == "feeder_status"


@pytest.mark.parametrize("lang", LANGS)
def test_feeder_status_returning_shows_counts_without_peer_names_for_crew(env, lang):
    s, tok = env
    lm = tok("Demo Lineman")
    op = tok("Demo Operator")
    s.voice_as(lm, "feeder number 2 pole 5 ki LC kavali")
    s.voice_as(lm, "feeder 2 pole 5")
    assert s.decide_as(op, "approve") is True
    s.voice_as(lm, "LC return")
    s.clear_as(tok("Ramesh"))

    reply_cr, st = s.voice_as(tok("Suresh"), "Mango feeder status", language_code=lang)
    assert st == "RETURNING"
    assert "Mango (Feeder #2)" in reply_cr and "RETURNING" in reply_cr and "1/3" in reply_cr
    for peer in ("Ramesh", "Mahesh"):
        assert peer not in reply_cr

    # Feeder #1 has no permit -> NO PERMIT
    reply_f1, _ = s.voice_as(lm, "any permit on Lotus", language_code=lang)
    assert "Lotus (Feeder #1)" in reply_f1 and "NO PERMIT" in reply_f1


@pytest.mark.parametrize("lang,expected_snippet", [
    ("te-IN", "actual line charge official ga confirm cheyandi"),
    ("hi-IN", "वास्तविक लाइन चार्ज"),
    ("en-IN", "confirm actual line charge and isolation through official utility procedure"),
])
def test_line_charge_question_never_claims_real_electrical_state(env, lang, expected_snippet):
    s, tok = env
    lm = tok("Demo Lineman")
    reply, st = s.voice_as(lm, "line charge unda?", language_code=lang)
    assert st == "IDLE"
    assert expected_snippet in reply
    assert "Lotus (Feeder #1)" in reply and "Mango (Feeder #2)" in reply and "Temple (Feeder #3)" in reply
    ev = _last_event(s)
    assert ev[0] == "status_query" and ev[1] is None and "kind=feeder_status" in (ev[4] or "")


@pytest.mark.parametrize("lang", LANGS)
def test_unknown_feeder_apologizes_and_lists_synthetic_feeders(env, lang):
    s, tok = env
    reply, st = s.voice_as(tok("Demo Lineman"), "feeder 5 status", language_code=lang)
    assert st == "IDLE"
    assert "#5" in reply
    for name in ("Lotus (#1)", "Mango (#2)", "Temple (#3)"):
        assert name in reply


def test_feeder_query_guards_preserve_negation_request_and_crew_question(env):
    s, tok = env
    lm = tok("Demo Lineman")
    # Real request with feeder + pole still creates READBACK.
    assert rules.classify_status_query("Feeder 2 pole 5 ki LC kavali", "IDLE", list(rules.CREW)) is None
    # Negation stays blocked.
    assert rules.classify_status_query("Feeder 2 pole 5 ki LC vaddu", "IDLE", list(rules.CREW)) is None
    s.voice_as(lm, "Feeder 2 pole 5 ki LC vaddu", language_code="te-IN")
    assert s.status()["state"] == "IDLE"
    assert rules.blocked_reason_code(_last_event(s)[0], "Feeder 2 pole 5 ki LC vaddu", "IDLE", "IDLE") == "NEGATION_OR_CANCEL"
    # Crew-confirmation question stays blocked.
    s.voice_as(lm, "Feeder 2 pole 5 ki LC kavali")
    s.voice_as(lm, "feeder 2 pole 5")
    assert s.decide_as(tok("Demo Operator"), "approve") is True
    s.voice_as(lm, "LC return")
    q = "Ramesh clear ayyada?"
    assert rules.classify_status_query(q, "RETURNING", list(rules.CREW)) is None
    s.voice_as(tok("Ramesh"), q, language_code="te-IN")
    assert s.status()["cleared"] == []
    assert rules.blocked_reason_code(_last_event(s)[0], q, "RETURNING", "RETURNING") == "QUESTION_NOT_CONFIRMATION"
