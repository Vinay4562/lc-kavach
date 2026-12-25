# Phase 4.3 — end-to-end workflow hardening

## Scope

Phase 4.3 adds HTTP-level integration coverage for the complete synthetic workflow:

1. Authenticated lineman submits a Telugu-English LC request through `/voice`.
2. The system performs deterministic parsing plus structured extraction, then asks for spoken read-back.
3. The lineman supplies the exact feeder and pole read-back.
4. An authenticated operator explicitly approves the request.
5. The lineman initiates the return workflow.
6. Ramesh, Suresh and Mahesh each sign in separately and submit their own spoken acknowledgment through `/voice`.
7. The operator dashboard shows the terminal returned state, all three individual confirmations and the audit trail.

The tests use a deterministic in-process Sarvam provider double. They exercise the real FastAPI routes, WAV validation, authentication, state transitions, authorization, and audit persistence. They do not make paid provider calls and do not claim live microphone or live Sarvam model verification.

## Added tests

- Complete authenticated voice workflow through HTTP routes.
- One crew account cannot submit another crew member's spoken identity.
- Speech provider outage fails closed without advancing permit state.

## Expected verification on Windows

```powershell
cd D:\Projects\lc-kavach
.\.venv\Scripts\Activate.ps1
python -m pytest -v
```

Expected collection is the previous 91 tests plus 3 new tests (94 total). If the count differs, inspect the collection summary rather than assuming success.

## Manual demonstration checklist

Use synthetic data only. Verify the UI at desktop and mobile widths.

- [ ] Lineman login and LC request
- [ ] Correct feeder/pole read-back
- [ ] Wrong or incomplete read-back remains blocked
- [ ] Operator approval is explicit
- [ ] Crew cannot confirm before return is pending
- [ ] Ramesh confirms only while signed in as Ramesh
- [ ] Suresh confirms only while signed in as Suresh
- [ ] Mahesh confirms only while signed in as Mahesh
- [ ] Duplicate confirmation does not add another crew member
- [ ] Final dashboard displays RETURNED and 3/3
- [ ] Audit history shows the sequence and does not expose raw transcripts
- [ ] Session expiry returns to login and does not produce repeated polling events

## Safety boundary

Voice recognition is not identity verification. Individual account authentication is the identity boundary for the demo; a voice phrase is only an acknowledgment input. A recorded acknowledgment does not prove physical presence, equipment isolation, testing, earthing, or field clearance. LC Kavach is a hackathon prototype using synthetic feeder and crew data, not an operational electrical permit system.

## Phase 4.4–9 extension bundle (read-only operator data services)

This revision adds a first implementation slice for the later dashboard/reporting phases:

- `GET /api/operator/permits?limit=100`: paginated-by-limit permit history (maximum 500).
- `GET /api/operator/feeders`: feeder occupancy overview. `HAS_OPEN_PERMIT` is a workflow indicator only, never an electrical safety or charge-clearance result.
- `GET /api/operator/audit?limit=250`: append-only audit projection, with no transcript or PIN data.
- `GET /api/operator/reports/summary`: permit-state and audit totals.
- `GET /api/operator/reports/permits.csv` and `/api/operator/reports/audit.csv`: operator-only CSV downloads.

All endpoints require an operator session and are read-only. The existing state machine, crew self-confirmation, explicit operator approval and 15-minute session expiry are unchanged. This bundle does not claim the entire Phase 4.4–9 scope is complete: session UX, notification delivery/read state, full user administration, PDF reporting, richer analytics and integrated dashboard panels remain in the acceptance backlog. Those require separate tests and should not be represented as finished.
