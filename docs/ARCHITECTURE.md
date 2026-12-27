# Architecture

    Browser (mic, 16 kHz WAV) -> FastAPI /voice -> Saaras v4 (speech to text)
        -> Sarvam-105B via Token Factory (advisory extraction, POST /v2/chat/completions)
        -> Sarvam Prism (POST /v2/systemone; LC_PRISM_ENABLED=off default in code, enabled on Render demo; advisory block-only check)
        -> rules.py (decides) -> Bulbul v4 Flash (speech) -> browser
    Field screen -> polls /api/field/overview every 3 s (role-scoped confirmations + feeder board)
    Operator page -> polls /dashboard every 3 s, posts /decide

| File | Job |
| --- | --- |
| app.py | Routes and Sarvam calls |
| rules.py | Parsing and state machine, no LLM |
| extraction.py | Sarvam-105B (via Token Factory) advisory extraction |
| operator_summary.py | Sarvam-105B (via Token Factory) advisory operator summary |
| prism_check.py | Sarvam Prism advisory ambiguity/negation check (block-only; live-verified 27 Dec 2026 on 4 synthetic cases) |
| translation.py | Mayura v1 operator-only advisory translation |
| document_ai.py | Sarvam Document AI (`sarvam-vision-v1`) advisory cross-check |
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
