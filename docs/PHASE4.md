# Phase 4 — Operator dashboard

## Implemented in this local prototype

- Premium responsive operator dashboard at `/operator`.
- Matching responsive, role-filtered login experience on both `/` and `/operator`.
- Login form uses semantic labels, keyboard submission, accessible error messaging, and account choices limited to the current screen's allowed roles.
- Authenticated, operator-role-only `GET /dashboard` endpoint.
- Read-only latest-permit summary, including terminal states (rejected/cancelled/mismatch).
- Crew confirmation list and timestamps.
- Latest 20 permit audit events, newest first.
- Audit view intentionally omits raw voice transcripts.
- Explicit approve/reject controls appear only while a permit is in `APPROVAL`.
- Five-second refresh and manual refresh.
- Safety notice clarifies that dashboard state is not proof of field safety and that the prototype has no switching, isolation, testing, earthing, or energization controls.

## Safety and data boundaries

- Synthetic demo users/feeders only.
- No external utility, SCADA, or production database integration.
- Dashboard GET is read-only and does not create audit events.
- Existing operator authentication and role checks protect the endpoint.
- Approval/rejection remains a deliberate authenticated operator action. No AI model can approve a permit.
- The dashboard does not establish electrical safety or replace official LC procedures.

## Verification

- Phase 4 tests cover operator-only access, unauthenticated denial, empty state, permit/crew/audit rendering data, omission of transcripts, terminal permit visibility, read-only event count, and a complete synthetic request → read-back → operator approval → crew return workflow.
- The end-to-end workflow test injects deterministic transcript text directly into the application state layer. It does not call Sarvam STT/TTS and is not a live microphone test.
- Local isolated run with a temporary SDK import shim: 86 passed, 1 SDK wire-request test deselected. That wire-request test requires the real Sarvam SDK and must be run in the user's Windows virtual environment.
- Note: the build environment did not have network access to install the Sarvam SDK. A temporary local SDK-shaped test stub was used only for the existing SDK wire-request test and was removed before packaging. The six live Sarvam API cases were already run separately by the user on Windows and are not claimed as part of this 86-test run.

## Local run

```powershell
python -m pytest -v
python -m uvicorn app:app --host 127.0.0.1 --port 8000
```

Open `http://127.0.0.1:8000/operator`.

Do not expose this prototype to a public network or connect it to real utility systems.
