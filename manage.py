"""Create new random PINs for the synthetic accounts. They are shown once and stored only as hashes."""
import os
import secrets

from dotenv import load_dotenv

from auth import AuthStore
from rules import CREW

load_dotenv()
store = AuthStore(os.getenv("LC_DB", "lc_kavach.db"))
for name in ["Demo Lineman", "Demo Operator", *CREW]:
    pin = f"{secrets.randbelow(10**6):06d}"
    store.set_pin(name, pin)
    print(f"{name:15} {pin}")
