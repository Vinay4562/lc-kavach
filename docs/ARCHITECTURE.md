# Architecture

    Browser (mic, 16 kHz WAV) -> FastAPI /voice -> Saaras v4 (speech to text)
        -> rules.py (decides) -> Bulbul v4 Flash (speech) -> browser
    Operator page -> polls /status every 2 s, posts /decide

| File | Job |
| --- | --- |
| app.py | Routes and Sarvam calls |
| rules.py | Parsing and state machine, no LLM |
| store.py | SQLite transactions and audit log |
| auth.py | PIN login, sessions, role checks |
| manage.py | Creates PINs |
| static/index.html | Field screen |
| static/operator.html | Operator screen |
| test_rules.py | Rule tests |

## States
IDLE -> READBACK -> APPROVAL -> ACTIVE -> RETURNING -> RETURNED

- READBACK mismatch -> IDLE
- APPROVAL rejected -> IDLE
- ACTIVE and RETURNING cannot be cancelled

## Limits
One current permit, shared by all visitors.
