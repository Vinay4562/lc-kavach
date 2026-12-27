from pathlib import Path

ROOT = Path(__file__).parent
AUTH_JS = (ROOT / "static" / "auth.js").read_text(encoding="utf-8")
INDEX_HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
OPERATOR_HTML = (ROOT / "static" / "operator.html").read_text(encoding="utf-8")


def test_login_screen_hides_dashboard_and_left_col():
    assert "body.auth-screen .content>.left-col" in AUTH_JS
    assert "body.auth-screen>main" in AUTH_JS
    assert "display:none!important" in AUTH_JS
    assert "[hidden]{display:none!important;}" in AUTH_JS
    assert "body.auth-screen{height:auto!important;" in AUTH_JS


def test_operator_and_lineman_use_distinct_workspace_classes():
    assert "operator-workspace" in AUTH_JS
    assert "lineman-workspace" in AUTH_JS


def test_operator_layout_preserves_desktop_scroll_and_mobile_navigation():
    assert "@media(min-width:901px) and (min-height:600px)" in OPERATOR_HTML
    assert "overscroll-behavior:contain" in OPERATOR_HTML
    assert ".section-tab:not(.active):hover:not(:disabled)" in OPERATOR_HTML
    assert ".section-tab.active,.section-tab.active:hover:not(:disabled)" in OPERATOR_HTML
    assert "position:sticky;top:0" in OPERATOR_HTML
    assert "[hidden]{display:none!important}" in OPERATOR_HTML
    for panel_id in (
        "overview-panel",
        "permits-panel",
        "feeders-panel",
        "audit-panel",
        "reports-panel",
        "accounts-panel",
        "translation-panel",
        "ai-summary-panel",
    ):
        assert f'id="{panel_id}"' in OPERATOR_HTML


def test_operator_mobile_responsive_tables_and_filters():
    assert "audit-filters" in OPERATOR_HTML
    assert "translation-grid" in OPERATOR_HTML
    assert "responsive-table" in OPERATOR_HTML
    assert "compact-table" in OPERATOR_HTML
    assert 'data-label="Permit"' in OPERATOR_HTML
    assert 'data-label="Timestamp"' in OPERATOR_HTML
    assert 'data-label="Account"' in OPERATOR_HTML
    assert "copyTranslation" in OPERATOR_HTML
    assert "translation-message" in OPERATOR_HTML


def test_lineman_voice_languages_match_backend_contract():
    assert 'value="te-IN"' in INDEX_HTML
    assert 'value="hi-IN"' in INDEX_HTML
    assert 'value="en-IN"' not in INDEX_HTML
    assert "$('c').hidden=true" in INDEX_HTML
    assert "friendlyMicError" in INDEX_HTML
    assert "permit-card" in INDEX_HTML
    assert "stopPolling()" in INDEX_HTML


def test_role_switching_and_consistent_login_branding():
    for needle in (
        "OPERATOR ACCESS",
        "FIELD ACCESS",
        "Operator sign in",
        "Lineman / Crew sign in",
        "Operator view",
        "Field view",
        "role-switch-btn",
        "role-switch-link",
        "Judges: demo PINs are in the final submission.",
        "body.auth-screen .topbar-inner",
        "body.auth-screen .content>.feeder-section",
        "body.auth-screen .content>.field-head",
        "body.auth-screen .content>.stage-banner",
        "body.auth-screen .content>.field-safety",
    ):
        assert needle in AUTH_JS
    assert "'/operator'" in AUTH_JS
    assert "'/'" in AUTH_JS
    # Safe navigation only — never weaken auth or store tokens in sessionStorage.
    assert "sessionStorage.setItem(" not in AUTH_JS
    assert "pin=" not in AUTH_JS.lower()


def test_field_desktop_grid_and_mobile_order_preserved():
    for needle in (
        "topbar-inner",
        "field-head",
        "Field Dashboard — Lineman / Crew",
        "grid-template-columns:minmax(0,1.12fr) minmax(380px,.88fr)",
        "grid-template-columns:repeat(3,minmax(0,1fr))",
        "@media(min-width:1024px)",
        "#app{position:sticky;top:14px}",
        "feeder-section",
        "field-safety",
        "aria-label=\"Tap to talk — start voice recording\"",
        "@media(max-width:900px)",
        "#app{order:2;position:static}",
        ".left-col{order:3",
        ".feeder-section{order:4}",
    ):
        assert needle in INDEX_HTML
    # Feeder board is a separate full-width card, not nested inside #permit-card.
    assert INDEX_HTML.index('id="feeder-board-wrap"') > INDEX_HTML.index("</section>", INDEX_HTML.index('id="permit-card"'))
