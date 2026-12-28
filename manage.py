"""Seed synthetic demo accounts.

When LC_SHOW_DEMO_PINS=on (or DEMO_PIN_* env vars are set), uses the exact single-source
PIN definitions from demo_config.py so login-page demo cards and seeded hashes never diverge.
When LC_SHOW_DEMO_PINS=off and no DEMO_PIN_* env vars are set, generates fresh random
6-digit PINs printed once to the terminal and stored only as salted hashes.
"""
import os
import secrets

from dotenv import load_dotenv

import demo_config
from auth import AuthStore

load_dotenv()
store = AuthStore(os.getenv("LC_DB", "lc_kavach.db"))
if demo_config.show_demo_pins():
    pins = demo_config.configured_demo_pins()
    store.sync_demo_pins(pins)
    for name in demo_config.DEMO_NAMES:
        print(f"{name:15} {pins[name]}")
else:
    overrides = demo_config.explicit_env_demo_pins()
    for name in demo_config.DEMO_NAMES:
        pin = overrides.get(name) or f"{secrets.randbelow(10**6):06d}"
        store.set_pin(name, pin)
        print(f"{name:15} {pin}")
