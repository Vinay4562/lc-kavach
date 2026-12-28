"""Tests for LC_SHOW_DEMO_PINS single-source demo credentials card and guardrails."""
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import app as web
import auth
import demo_config

ROOT = Path(__file__).parent
AUTH_JS = (ROOT / "static" / "auth.js").read_text(encoding="utf-8")
INDEX_HTML = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
OPERATOR_HTML = (ROOT / "static" / "operator.html").read_text(encoding="utf-8")
README_MD = (ROOT / "README.md").read_text(encoding="utf-8")


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.delenv("LC_SHOW_DEMO_PINS", raising=False)
    for acct in demo_config.DEMO_ACCOUNTS:
        monkeypatch.delenv(acct["env"], raising=False)
    store = auth.AuthStore(tmp_path / "demo.db")
    monkeypatch.setattr(web, "store", store)
    http = TestClient(web.app)
    return store, http


def test_flag_defaults_off_and_leaks_zero_pins_in_api_or_html(env):
    store, http = env
    assert demo_config.show_demo_pins() is False
    for path in ("/api/demo-accounts", "/api/demo-accounts?workspace=field", "/api/demo-accounts?workspace=operator"):
        res = http.get(path)
        assert res.status_code == 200
        assert res.json() == {"enabled": False, "notice": "", "accounts": []}
        assert res.headers.get("cache-control") == "no-store"
    defaults = demo_config.configured_demo_pins()
    for pin in defaults.values():
        assert pin not in INDEX_HTML
        assert pin not in OPERATOR_HTML
        assert pin not in AUTH_JS
        assert pin not in README_MD


def test_flag_on_returns_exact_single_source_pins_and_syncs_db(env, monkeypatch):
    store, http = env
    monkeypatch.setenv("LC_SHOW_DEMO_PINS", "on")
    monkeypatch.setenv("DEMO_PIN_LINEMAN", "654321")
    monkeypatch.setenv("DEMO_PIN_OPERATOR", "765432")
    pins = demo_config.configured_demo_pins()
    store.sync_demo_pins(pins)

    field = http.get("/api/demo-accounts?workspace=field").json()
    assert field["enabled"] is True
    assert "Synthetic demo data only." in field["notice"]
    assert "AI advises, deterministic rules decide." in field["notice"]
    assert {a["name"] for a in field["accounts"]} == {"Demo Lineman", "Ramesh", "Suresh", "Mahesh"}
    by_name = {a["name"]: a["pin"] for a in field["accounts"]}
    assert by_name["Demo Lineman"] == "654321"
    for name, pin in by_name.items():
        # Every displayed PIN actually authenticates against the DB!
        assert store.login(name, pin)["name"] == name

    op = http.get("/api/demo-accounts?workspace=operator").json()
    assert op["enabled"] is True
    assert [a["name"] for a in op["accounts"]] == ["Demo Operator"]
    assert op["accounts"][0]["pin"] == "765432"
    assert store.login("Demo Operator", "765432")["role"] == "operator"


def test_non_demo_accounts_never_exposed_even_when_flag_on(env, monkeypatch):
    store, http = env
    monkeypatch.setenv("LC_SHOW_DEMO_PINS", "on")
    pins = demo_config.configured_demo_pins()
    store.sync_demo_pins(pins)

    with sqlite3.connect(store.path) as db:
        db.execute(
            "INSERT INTO users(name, role, active, is_demo) VALUES('Real User', 'operator', 1, 0)"
        )
        db.commit()
    store.set_pin("Real User", "987654")

    data = http.get("/api/demo-accounts").json()
    names = {a["name"] for a in data["accounts"]}
    assert "Real User" not in names
    assert "987654" not in str(data)


def test_demo_accounts_protected_from_pin_change_and_deactivation_when_flag_on(env, monkeypatch):
    store, http = env
    monkeypatch.setenv("LC_SHOW_DEMO_PINS", "on")
    pins = demo_config.configured_demo_pins()
    store.sync_demo_pins(pins)
    op_hdr = {"Authorization": "Bearer " + store.login("Demo Operator", pins["Demo Operator"])["token"]}
    accounts = http.get("/api/operator/users", headers=op_hdr).json()["items"]
    ramesh_id = next(a["id"] for a in accounts if a["name"] == "Ramesh")

    r_pin = http.post(f"/api/operator/users/{ramesh_id}/pin", headers=op_hdr, json={"pin": "112233"})
    assert r_pin.status_code == 409
    r_deact = http.post(f"/api/operator/users/{ramesh_id}/deactivate", headers=op_hdr)
    assert r_deact.status_code == 409
    # Ramesh can still sign in with the seeded demo PIN.
    assert store.login("Ramesh", pins["Ramesh"])["name"] == "Ramesh"
    # Audit logs record protection without leaking PINs.
    with sqlite3.connect(store.path) as db:
        ev = db.execute("SELECT action, detail FROM events WHERE action='account_demo_protected'").fetchall()
    assert len(ev) == 2
    assert all(pins["Ramesh"] not in (d or "") and "112233" not in (d or "") for _, d in ev)


def test_invalid_workspace_rejected_and_auth_js_fill_without_auto_submit(env):
    _, http = env
    assert http.get("/api/demo-accounts?workspace=admin").status_code == 422
    for needle in (
        "/api/demo-accounts?workspace=",
        "Hackathon demo — synthetic data only",
        "Use this demo account",
        "Copy",
        "demo-creds-card",
        "demo-use-btn",
        "demo-copy-btn",
    ):
        assert needle in AUTH_JS, needle
    # Button fills form & focuses submit — never auto-submits!
    assert "form.requestSubmit()" not in AUTH_JS
    assert "pin=" not in AUTH_JS.lower()
    assert "sessionStorage.setItem(" not in AUTH_JS


def test_manage_py_seeds_matching_single_source_pins_when_flag_on(tmp_path):
    import os, subprocess, sys
    db_path = tmp_path / "seed.db"
    env_vars = {
        **os.environ,
        "LC_DB": str(db_path),
        "LC_SHOW_DEMO_PINS": "on",
        "DEMO_PIN_LINEMAN": "314159",
        "DEMO_PIN_OPERATOR": "271828",
    }
    res = subprocess.run(
        [sys.executable, str(ROOT / "manage.py")],
        env=env_vars, capture_output=True, text=True, check=True,
    )
    assert "314159" in res.stdout and "271828" in res.stdout
    seeded = auth.AuthStore(db_path)
    assert seeded.login("Demo Lineman", "314159")["role"] == "lineman"
    assert seeded.login("Demo Operator", "271828")["role"] == "operator"
