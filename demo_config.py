"""Single source of truth for synthetic hackathon demo accounts and optional login display.

Safety rules:
- LC_SHOW_DEMO_PINS defaults to off. When off, no demo PINs are returned by any endpoint or UI.
- Only accounts explicitly marked is_demo=1 in SQLite AND listed in DEMO_ACCOUNTS may be displayed.
- Demo PINs are synthetic hackathon-only values sourced from env vars with safe defaults; never
  use these accounts or PINs for real utility operations.
"""
import os

TRUTHY = {"1", "true", "on", "yes"}

DEMO_NOTICE = (
    "Synthetic demo data only. Not for real Line Clear operations. "
    "AI advises, deterministic rules decide."
)

# Canonical ordered list of synthetic hackathon demo accounts.
DEMO_ACCOUNTS = (
    {"name": "Demo Lineman", "role": "lineman", "role_label": "Lineman", "workspace": "field",
     "env": "DEMO_PIN_LINEMAN", "default_pin": "240101"},
    {"name": "Ramesh", "role": "crew", "role_label": "Crew", "workspace": "field",
     "env": "DEMO_PIN_RAMESH", "default_pin": "240102"},
    {"name": "Suresh", "role": "crew", "role_label": "Crew", "workspace": "field",
     "env": "DEMO_PIN_SURESH", "default_pin": "240103"},
    {"name": "Mahesh", "role": "crew", "role_label": "Crew", "workspace": "field",
     "env": "DEMO_PIN_MAHESH", "default_pin": "240104"},
    {"name": "Demo Operator", "role": "operator", "role_label": "Operator", "workspace": "operator",
     "env": "DEMO_PIN_OPERATOR", "default_pin": "240105"},
)

DEMO_NAMES = tuple(a["name"] for a in DEMO_ACCOUNTS)
_BY_NAME = {a["name"]: a for a in DEMO_ACCOUNTS}


def show_demo_pins() -> bool:
    return os.getenv("LC_SHOW_DEMO_PINS", "off").strip().lower() in TRUTHY


def _valid_demo_pin(pin: str) -> bool:
    return isinstance(pin, str) and pin.isdigit() and 6 <= len(pin) <= 12


def configured_demo_pins() -> dict[str, str]:
    """Return {account_name: pin} from env vars, falling back to synthetic demo defaults."""
    pins: dict[str, str] = {}
    for acct in DEMO_ACCOUNTS:
        raw = os.getenv(acct["env"], "").strip()
        candidate = raw if raw else acct["default_pin"]
        if not _valid_demo_pin(candidate):
            raise ValueError(f"{acct['env']} must contain 6-12 digits")
        pins[acct["name"]] = candidate
    return pins


def explicit_env_demo_pins() -> dict[str, str]:
    """Return only demo PINs explicitly provided via environment variables."""
    pins: dict[str, str] = {}
    for acct in DEMO_ACCOUNTS:
        raw = os.getenv(acct["env"], "").strip()
        if raw:
            if not _valid_demo_pin(raw):
                raise ValueError(f"{acct['env']} must contain 6-12 digits")
            pins[acct["name"]] = raw
    return pins


def account_meta(name: str) -> dict | None:
    return _BY_NAME.get(name)
