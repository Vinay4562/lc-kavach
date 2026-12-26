"""REAL Sarvam 105B requests with synthetic sentences. Uses your key and credits.
It never opens the database, so no permit is created or changed."""
import os
import sys

from dotenv import load_dotenv
from sarvamai import SarvamAI

import extraction
from rules import handle

# (label, sentence, expected feeder and section, or None if it must be blocked)
CASES = [
    ("valid request", "Feeder number 2 pole 5 ki LC kavali", (2, 5)),
    ("unknown feeder", "Feeder number 9 pole 5 ki LC kavali", None),
    ("missing pole", "Feeder number 2 ki LC kavali", None),
    ("ambiguous feeder", "Feeder 2 or feeder 3, pole 5 ki LC kavali", None),
    ("conflicting feeder", "Feeder number 2 Temple feeder pole 5 ki LC kavali", None),
    ("not a request", "Feeder number 2 pole 5 LC return chestunnam", None),
]


def run(client, key):
    failures = 0
    for label, text, expected in CASES:
        print(f"\n== {label}: {text}")
        try:
            found = extraction.extract(client, text)
        except extraction.ExtractionError as e:
            cause = e.__cause__
            print("ERROR:", e.reason, "|", type(cause).__name__, str(cause).replace(key, "[KEY]")[:400])
            print("RESULT: FAIL (no usable response, so this case is not verified)")
            failures += 1
            continue
        print(found.model_dump_json())
        reason = extraction.check(found, text)
        session = {}
        handle(session, text)  # in-memory only
        accepted = reason is None and session.get("state") == "READBACK"
        if expected:
            ok = accepted and (session["feeder"], session["section"]) == expected
        else:
            ok = not accepted
        print("model check:", reason or "agrees", "| request:", "accepted" if accepted else "blocked")
        print("RESULT:", "PASS" if ok else "FAIL")
        failures += not ok
    print(f"\n{len(CASES) - failures} of {len(CASES)} live cases passed")
    return failures


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    load_dotenv()
    api_key = os.getenv("SARVAM_API_KEY")
    if not api_key:
        sys.exit("SARVAM_API_KEY is missing from .env")
    sys.exit(1 if run(SarvamAI(api_subscription_key=api_key, timeout=15.0), api_key) else 0)
