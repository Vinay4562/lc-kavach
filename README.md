# LC Kavach

Telugu + English voice check for electricity Line Clear (LC) permits.

**Prototype only.** It switches no equipment, uses made-up data and does not replace official LC procedure.

## Works today
- Voice request with feeder and pole read-back; mismatches are blocked
- Operator approve / reject
- LC return held until all three crew names are confirmed
- Questions and negations are not accepted as confirmation
- Permit state saved in SQLite with an append-only audit log

## Not built yet
Speaker verification and deployment. This prototype remains local-only and does not integrate with real utility systems.

## Sarvam 105B check
A new lineman request is also sent to `sarvam-105b` through Chat Completions V2 (`POST /v2/chat/completions`) for structured extraction. The result can only block a request. `rules.py` decides, and read-back and operator approval still apply.

| Testing | Status |
| --- | --- |
| Automated | 97 tests passed in the latest user-provided Windows run; rerun `python -m pytest -v` after applying any further changes |
| Live Sarvam 105B | Not independently verified in the latest acceptance evidence; run `python check_sarvam.py` to verify (uses API credits) |
| Live speech pipeline | Saaras STT and Bulbul TTS still require a separate end-to-end microphone test |

Run `python check_sarvam.py` for six live cases (uses credits, touches no permit). `EXTRACTION=off` uses rules only. Details: `docs/SARVAM.md`.

Optional `.env` settings: `MAX_AUDIO_BYTES`, `RATE_LOGIN_PER_MIN`, `RATE_VOICE_PER_MIN`, `RATE_API_PER_MIN`, `LOG_FILE`.

## Run
    python -m venv .venv
    .venv\Scripts\activate          (Mac/Linux: source .venv/bin/activate)
    pip install -r requirements.txt
    copy .env.example .env          (Mac/Linux: cp)
    python manage.py               (creates PINs, shown once)
    uvicorn app:app --reload

Add your key to `.env`. Data is saved in `lc_kavach.db` (set `LC_DB` to change).
Tests: `pip install -r requirements-dev.txt` then `pytest`. Field screen: http://localhost:8000 · Operator: http://localhost:8000/operator

## Demo script
1. "Feeder number 2 pole 5 ki LC kavali"
2. "Feeder 2 pole 5"
3. Operator logs in and presses Approve
4. "LC return"
5. Each crew member logs in and says their own name with "clear", or presses the button

The lineman does steps 1, 2 and 4. Use a separate tab for each role. Sessions last 15 minutes.

## Documents
See `docs/`: PRD, MVP, ARCHITECTURE, SARVAM, API, DATABASE, SECURITY, DEVELOPMENT, TESTING.

## Phase 4 operator dashboard

The responsive premium operator dashboard is available at `/operator`. The lineman/crew voice screen at `/` and the operator dashboard share a polished, role-filtered sign-in experience. It uses the operator-only, read-only `/dashboard` endpoint to display the latest permit, crew confirmations, and recent audit events. Raw transcripts are not returned. Explicit approve/reject controls are shown only when the permit is waiting in `APPROVAL`.

See [`docs/PHASE4.md`](docs/PHASE4.md) for scope, safety boundaries, verification notes, and local run instructions. This remains a synthetic-data prototype and is not an electrical safety system.


## Phase 4.1 — crew confirmation UX and audit clarity

- Lineman and crew accounts now see distinct workspaces. The lineman sees the voice assistant and an explicit reminder that speaking another person's name does not authenticate that person.
- Crew accounts see a personal confirmation panel with their authenticated name and their own status only.
- `GET /crew-status` is crew-role protected and returns only the signed-in crew member's own confirmation record. It does not expose other crew members' status.
- `POST /clear` returns the authenticated crew member's confirmation result and timestamp. The UI displays a durable success state and hides the action after confirmation.
- Operator dashboard rows show individual confirmation timestamps and explain the remaining crew count.
- Audit events use readable labels and explanations while retaining the original append-only event data. Raw voice transcripts remain excluded from the dashboard response.
- Added tests for crew-status role restrictions, privacy between crew accounts, confirmation state persistence, duplicate submission behavior and the full synthetic workflow.

### Phase 4.1 validation

Local isolated suite: 88 passed, 1 deselected. The deselected test exercises the real Sarvam SDK wire request and must be run in the developer's Windows virtual environment with the installed SDK. No live Sarvam API, microphone, field equipment or production utility system was used in this isolated test run.

### Manual verification

1. Sign in as Demo Lineman and complete a synthetic request, read-back and operator approval.
2. From Demo Lineman, say `LC return`. The lineman screen should explain that crew members must confirm individually.
3. Sign in as Ramesh. The page should show Ramesh's own confirmation status and the confirm button only while the return is waiting.
4. Confirm once. The page should show a recorded success state. Refreshing should retain that state.
5. Sign in as Suresh and Mahesh separately and repeat.
6. Sign in as Demo Operator. Verify 3/3 confirmations, individual confirmation timestamps and the audit trail.
7. Try `/crew-status` as a lineman or operator. It must return 403.

The confirmation control records a prototype workflow acknowledgment only. It does not authenticate physical presence, verify actual field clearance, or replace official safety procedures.


## Phase 4.3 — end-to-end workflow hardening

See `docs/PHASE4_3.md` for the HTTP-level synthetic workflow tests and manual demo checklist. The automated provider is mocked; live Sarvam API behavior remains a separate verification.

## Operator data and reporting APIs (Phase 4.4–9 work in progress)

The current extension provides operator-authenticated, read-only permit history, feeder overview, audit history, summary and CSV export endpoints. See `docs/PHASE4_3.md` for the routes and safety semantics. These are not electrical safety indicators. The broader Phase 4.4–9 milestone is not complete until the remaining UX, notification, user-management, PDF and integrated dashboard work has been implemented and verified.
