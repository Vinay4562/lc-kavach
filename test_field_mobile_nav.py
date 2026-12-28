"""UI regression tests for Field Dashboard mobile-only bottom navigation (<=768px)."""
from pathlib import Path
import re

ROOT = Path(__file__).parent
INDEX_HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
AUTH_JS = (ROOT / "static" / "auth.js").read_text(encoding="utf-8")


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(fg: str, bg: str) -> float:
    l1, l2 = sorted((_luminance(fg), _luminance(bg)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


def test_field_bottom_nav_tabs_and_accessibility_markup():
    for needle in (
        'id="field-bottom-nav"',
        'role="tablist"',
        'aria-label="Field mobile navigation"',
        'id="field-tab-voice"',
        'id="field-tab-permit"',
        'id="field-tab-crew"',
        'id="field-tab-feeders"',
        'id="field-more-btn"',
        'role="tab"',
        'data-field-tab="voice"',
        'data-field-tab="permit"',
        'data-field-tab="crew"',
        'data-field-tab="feeders"',
        'aria-selected="true"',
        'aria-controls="field-more-sheet"',
        'aria-haspopup="dialog"',
        "<span>Voice</span>",
        "<span>Permit</span>",
        "<span>Crew</span>",
        "<span>Feeders</span>",
        "<span>More</span>",
        "ArrowRight",
        "ArrowLeft",
        "min-height:52px",
        "env(safe-area-inset-bottom",
        "calc(86px + env(safe-area-inset-bottom,0px))",
        "grid-template-columns:repeat(5,minmax(0,1fr))",
    ):
        assert needle in INDEX_HTML, needle


def test_field_mobile_nav_hidden_on_desktop_and_login_screen():
    # Base rule before @media(max-width:768px) keeps nav/sheet/crew helpers hidden on desktop.
    # Updated: removed duplicate `#blocked-banner-global` mirror; `#blocked-banner` is now one unified slim bar.
    desktop_hide = ".mobile-bottom-nav,.more-backdrop,.more-sheet,.crew-empty-state,.crew-voice-jump{display:none}"
    assert desktop_hide in INDEX_HTML
    assert INDEX_HTML.index(desktop_hide) < INDEX_HTML.index("@media(max-width:768px)")
    # Login screen hides shared nav/sheet classes and slim bars.
    assert "body.auth-screen .mobile-bottom-nav" in AUTH_JS
    assert "body.auth-screen .more-sheet" in AUTH_JS
    assert "body.auth-screen .more-backdrop" in AUTH_JS
    assert "body.auth-screen .slim-bar{display:none!important}" in INDEX_HTML
    # Desktop 2-column grid and sticky voice column stay intact.
    assert "grid-template-columns:minmax(0,1.12fr) minmax(380px,.88fr)" in INDEX_HTML
    assert "@media(min-width:1024px)" in INDEX_HTML
    assert "#app{position:sticky;top:14px}" in INDEX_HTML


def test_field_mobile_header_compact_and_more_sheet_items():
    # Updated for field mobile header parity: compact 44x44 glass icon buttons
    # (Alerts, Switch role, Log out) live in the top-right header like operator,
    # and duplicate Switch role / Log out rows were removed from the More sheet.
    assert "body.lineman-workspace .session-controls{grid-column:2;grid-row:1;}" in AUTH_JS
    assert "body.lineman-workspace .session-controls{display:none!important}" not in INDEX_HTML
    assert 'id="field-more-role-switch"' not in INDEX_HTML
    assert 'id="field-more-logout"' not in INDEX_HTML
    for needle in (
        'id="field-more-sheet"',
        'id="field-more-backdrop"',
        'aria-modal="true"',
        'id="field-more-alerts"',
        'id="field-more-unread"',
        'id="field-more-fx"',
        'id="field-more-fx-state"',
        'id="field-more-session"',
        "Workflow updates and operator decisions for this account.",
        "Toggle approval and return celebration sound effects.",
        "15-minute expiry · Protected synthetic session.",
        "trapFieldMoreFocus",
        "closeFieldMoreSheet",
        "openFieldMoreSheet",
        "Synthetic demonstration data only — no switching, isolation, testing, earthing, or energization controls.",
    ):
        assert needle in INDEX_HTML, needle
    # Single-row expandable field notice strip + consistent Feeder # capitalization.
    assert 'class="field-notice-strip"' in INDEX_HTML
    assert "function formatFeeder(" in (ROOT / "static" / "operator.html").read_text(encoding="utf-8")


def test_field_single_panel_switching_preserves_voice_session_and_banners():
    # Updated: `#blocked-banner` moved outside `#app` as a single unified slim bar (no duplicate global mirror).
    for needle in (
        'body.lineman-workspace[data-field-tab="voice"] .left-col',
        'body.lineman-workspace[data-field-tab="voice"] .feeder-section',
        'body.lineman-workspace[data-field-tab="permit"] #app',
        'body.lineman-workspace[data-field-tab="crew"] #permit-card{display:contents}',
        'body.lineman-workspace[data-field-tab="feeders"] #app',
        'id="blocked-banner"',
        'id="stage-banner"',
        "setBlockedBar(",
        'id="crew-empty-state"',
        'id="crew-go-voice-btn"',
    ):
        assert needle in INDEX_HTML, needle
    assert 'id="blocked-banner-global"' not in INDEX_HTML
    assert 'id="personality-banner"' not in INDEX_HTML

    # Switching tabs must never abort recording, stop visuals, or stop TTS.
    fn_match = re.search(r"function setFieldTab\(tab.*?\n\}", INDEX_HTML, flags=re.S)
    assert fn_match, "setFieldTab function missing"
    body = fn_match.group(0)
    for forbidden in ("stopVisual(", "rec.stop(", "ttsPlaying=false", "stopPolling("):
        assert forbidden not in body, forbidden


def test_field_badge_logic_languages_applause_and_reduced_motion():
    for needle in (
        "function syncCrewTabBadge(overview)",
        "const hasPending=st==='RETURNING'&&total>0&&confirmed<total;",
        "badge.classList.toggle('is-urgent',ownUrgent);",
        "function syncPermitTabDot()",
        "if(activeFieldTab!=='permit'){permitChangedUnread=true;syncPermitTabDot()}",
        "if(tab==='permit'){permitChangedUnread=false;syncPermitTabDot()}",
        "function syncFieldMoreUnread()",
        "new MutationObserver(syncFieldMoreUnread)",
        "function syncVoiceTabDot(state)",
        # Combined reduced-motion rule disables urgent badge pulse + slim-bar collapse animations.
        ".mobile-nav-badge.is-urgent,.slim-bar-collapse,.slim-bar-chevron{transition:none!important;animation:none!important}",
        'value="te-IN"',
        'value="hi-IN"',
        'value="en-IN"',
        "lc_voice_lang:",
        "toggleFxMute",
    ):
        assert needle in INDEX_HTML, needle


def test_field_mobile_nav_colors_meet_wcag_aa_contrast():
    # Inactive tab label, active tab label, crew red badge, More gold badge.
    assert _contrast("#425870", "#ffffff") >= 4.5
    assert _contrast("#174ba8", "#eaf2ff") >= 4.5
    assert _contrast("#ffffff", "#b42e3a") >= 4.5
    assert _contrast("#0b2038", "#f0b94c") >= 4.5
