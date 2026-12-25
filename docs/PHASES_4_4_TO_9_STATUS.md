# LC Kavach — Phases 4.4 to 9 integration status

## Delivered in this archive

- Operator-only permit history endpoint with bounded result count.
- Operator-only feeder board projection.
- Operator-only audit projection that omits transcript and credential fields.
- Operator-only summary report.
- Operator-only CSV exports for permit history and audit events.
- Feeder-board permit counts use distinct permit and crew identifiers, preventing join fan-out from inflating totals.
- Unit/API-level tests for these read-only projections.

## Not yet complete

This is an integration increment, not a claim that all Phase 4.4–9 work is finished. The following remain before the milestone can be called complete:

1. Session-expiry UX: visible countdown/warning and safe unsaved-recording handling. The existing server-side 15-minute expiry remains unchanged.
2. Fully integrated operator UI for permit history, feeder board, filters, audit search and export links.
3. Notification persistence, per-user delivery/read state and notification UI.
4. Operator-managed user/crew account administration and crew assignment workflows, with audit coverage.
5. PDF reports and validated report layouts.
6. Expanded analytics and multi-permit edge-case coverage.
7. Live Sarvam speech/105B/TTS verification and desktop/mobile manual acceptance.

## Verification notes

- Python compile check passed.
- The user subsequently reported a Windows run of the then-current local suite with 97 passed. That result predates the feeder-board count fix in this revision. This container does not have the real `sarvamai` package, so it cannot independently verify the SDK wire contract or live provider behavior.
- Run the complete suite on the user's Windows virtual environment with the real Sarvam SDK before accepting this increment:

```powershell
python -m pytest -v
```

Rerun the complete suite after applying this revision, including `test_wire_request_sends_null_reasoning_to_v2`.

## Safety

All new endpoints are read-only and operator-authenticated. Feeder board status is a workflow summary, not a safety clearance. This prototype does not perform switching, isolation, testing, earthing or energization and must not replace official procedures.

## Session-expiry UX implementation update (25 December 2026)

The first Phase 4.4–9 backlog item has an implementation increment on `main`:

- The shared sign-in header displays a live countdown based on the server-issued `expires_in` value.
- At two minutes remaining, the countdown is visually emphasized and its accessible label/title advises the user to finish or discard unsent work.
- At the 15-minute client countdown boundary, the UI returns to sign-in. The server-side 15-minute expiry remains authoritative and unchanged.
- The field screen registers a cleanup handler. If the session expires or the user logs out while microphone recording is still active, the recording is stopped and discarded rather than submitted under an expired session.
- A server 401 still immediately expires the local session and stops background polling through the shared API wrapper.

**Acceptance is pending.** Run the full Windows pytest suite and manually verify countdown persistence across refresh, warning visibility, expiry during an active recording, and expiry on the operator dashboard. The browser-side behavior is not covered by the existing Python tests. Do not mark this item complete until those checks pass.
