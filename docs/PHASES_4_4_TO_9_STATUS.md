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

1. **Session-expiry UX: accepted** — visible countdown/warning and safe unsent-recording handling; server-side 15-minute expiry unchanged.
2. **Operator UI: accepted** — five sections, filters, CSV exports, 98/98 regression tests, non-operator API authorization (403) and 390 × 844 mobile layout including horizontal table scrolling verified by owner.
3. **Phase 5A implementation on `main`; tests pending** — notification persistence, per-user delivery/read state and authenticated API. Notification UI remains Phase 5B.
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

**Acceptance reported passed by the project owner on 25 December 2026.** The owner confirmed local Git synchronization and successful browser acceptance of the session-expiry behavior. The full Windows pytest run also reported 98 passed, with one non-blocking Starlette/httpx deprecation warning. Browser acceptance was manually performed and is not represented by the Python test suite.

## Operator console UI implementation update (25 December 2026)

The operator page now includes five sections:

- Overview: existing latest-permit view, explicit operator decision controls, crew confirmations and recent audit trail.
- Permit history: bounded API retrieval, text search, state filter and selectable result limit.
- Feeder board: open/returning permit and crew confirmation counts, with a persistent warning that these are workflow indicators only.
- Audit log: bounded event retrieval, text search and action filter. The UI consumes the safe audit projection and does not request raw transcripts or credential fields.
- Reports: summary tiles and authenticated permit/audit CSV downloads.

The page uses the existing operator-authenticated read-only endpoints. No schema changes, database writes, new workflow transitions or electrical control behavior were introduced. The existing five-second overview refresh and explicit approval/rejection actions remain in place.

Static source checks found no duplicate HTML IDs and confirmed all five panel identifiers and the API route references. **Acceptance status (25 December 2026):** owner-reported Windows regression passed (98/98); all five sections visually verified; permit and audit filters passed; both CSV exports downloaded and were inspected; non-operator authorization was verified with `/dashboard`, `/api/operator/permits` and `/api/operator/audit` all returning 403 for Demo Lineman; mobile screenshots show the five-section layout rendering at 390 × 844 with responsive cards and horizontally scrollable navigation. **Final small-screen check passed:** owner confirmed horizontal scrolling works correctly inside both wide tables. The Operator Dashboard milestone is accepted.


## Phase 5A — notification persistence and API (25 December 2026)

Implemented on `main`:

- Added a `notifications` table with per-user ownership, permit reference, event kind, safe title/message, UTC creation timestamp and nullable read timestamp.
- Added an index for per-user newest-first notification retrieval.
- Added authenticated list/unread-count and mark-one-read endpoints for lineman, operator and crew roles.
- Notification records are written in the same SQLite transaction as the successful workflow event. A notification storage failure rolls back that workflow transaction.
- Initial event routing: new request to operators; approval/rejection to permit holder and assigned crew; return request to assigned crew; crew confirmations to holder and operators; completed return to holder, assigned crew and operators.
- Notification text is system-authored and does not include raw speech transcripts, credentials or AI-generated instructions.
- Users cannot retrieve or mark another user's notification; inaccessible IDs return 404.
- No notification operation changes permit state or represents electrical safety clearance.

**Acceptance pending:** run the complete Windows pytest suite, verify API tests and perform a read-only manual role-isolation check. The notification UI, unread badge and notification history are Phase 5B and are not yet implemented.


### Phase 5A regression correction (25 December 2026)

The first Windows full-suite run after Phase 5A returned 103 passed and 1 failed. The failure showed that the final crew confirmation can append both `crew_confirmed` and `returned` audit events in one transaction, while the notification router inspected only the first new event. Updated `auth.py` to process every newly appended event in order, so both notifications are persisted. The correction is committed as `0ba83a90c7a24abf8f52f4be549d21153832d274`. **Re-test required; Phase 5A acceptance remains pending until the full Windows suite passes.**


### Phase 5A regression follow-up — clear-action notification routing
- Reproduced after commit `0ba83a9`: the event loop in `voice_as()` was correct, but crew confirmations from `clear_as()` called `_voice()` directly and bypassed notification routing.
- Added shared `_notify_workflow_events()` dispatch and invoked it from both `voice_as()` and `clear_as()`, within the same transaction.
- Fix commit: `4b7c6425e99756b717b77510dc1574feb7cc1b90` (`fix: route notifications for crew clear actions`).
- Status: implementation committed to `main`; local pull and focused/full test verification pending. Phase 5A remains unaccepted until tests pass.


## Phase 5A acceptance — 25 December 2026
- Owner pulled the notification routing correction on `main`; working tree was clean.
- Focused notification suite: **6 passed**.
- Full Windows pytest suite: **104 passed**, one non-blocking Starlette/httpx deprecation warning.
- The final crew confirmation notification regression is resolved. Phase 5A backend is accepted.

## Phase 5B — notification interface implementation
- Added a shared notification center to the authenticated header for lineman, operator and crew roles.
- Displays unread count and up to 30 recent private notifications; panel opens on demand.
- Supports marking an individual notification as read and refreshes the list every 15 seconds while signed in.
- Stops polling and removes the notification panel when the session ends or expires.
- Notification strings are escaped before rendering; API ownership checks remain authoritative.
- Implementation commit: `76beed55ce89cce4d8981ea4ec1b41bd4208c736` (`feat: add role-private notification center`).
- Documentation commit: `dc103419107d9e982da4e77759a510216595460d`.
- Status: implementation committed to `main`; browser/manual role acceptance and post-Phase-5B regression verification pending.
## Phase 5B acceptance — 25 December 2026

The Phase 5B notification interface is accepted following owner-reported local verification.

**Automated verification on the owner's Windows environment:**
- Pulled the latest `main` using `git pull --ff-only origin main`.
- `git status --short` returned no changes.
- `node --check .\static\auth.js` passed with no syntax errors.
- Full regression suite: **104 passed**, one non-blocking Starlette/httpx deprecation warning.

**Browser/manual acceptance reported passed by the project owner:**
- Notification button and panel display correctly for the authenticated operator.
- Unread count and individual mark-as-read behavior work; unread count changed from 1 to 0 after marking the notification read.
- Operator received the new LC request notification for Permit #6.
- Demo Lineman received the approval notification for Permit #6.
- Crew notification privacy was manually checked for Ramesh, Suresh and Mahesh; each account sees only its own notifications.
- Automatic notification refresh was manually verified.
- Notification panel cleanup on logout was manually verified.

**Status: Phase 5B accepted.** This acceptance covers the notification interface and the checks listed above. It does not mean all Phase 4.4–9 backlog items are complete. No deployment, external utility integration or electrical control functionality is included.

## Phase 6A — operator account lifecycle backend (25 December 2026)

Implemented directly on the existing `main` branch:

- Added an idempotent `users.active` schema upgrade. Existing user IDs, PIN hashes, salts, permit history and crew rows are preserved.
- Added operator-only account listing that returns only ID, name, role and active status; credential and session fields are never returned.
- Added account deactivation with active-session invalidation and login denial for inactive accounts.
- Added operator PIN reset with salted scrypt hashing, lockout reset and invalidation of all target sessions.
- Prevents deactivation of the last active operator.
- Prevents deactivation of an account referenced as holder or crew on an active permit.
- Account lifecycle actions are recorded in the existing append-only audit event table.
- Added `test_phase6.py` covering account-list secrecy, operator authorization, deactivation/session invalidation, last-operator protection, active-permit protection, PIN reset and audit records.

**Scope boundary:** account creation and editable crew assignment are deferred to a subsequent Phase 6 increment. The current permit workflow uses a fixed crew roster and must be converted to a validated dynamic roster before newly created crew members can safely participate. No permit state transitions or electrical-control behavior were added.

**Phase 6A status:** backend implementation committed to `main`; owner Windows regression passed with 113/113 tests. Browser acceptance of the account lifecycle endpoints and UI remains pending.

## Phase 6B — operator account management UI (25 December 2026)

Implemented directly on `main`:

- Added an Account Management section to the existing operator console navigation.
- Lists account name, role and active/inactive status using the operator-only account API.
- Provides explicit confirmation before PIN reset or deactivation.
- PIN entry is handled as a one-time browser prompt, validated client-side for 6–12 digits, sent only over the authenticated local API request, and never rendered into the page or shown again.
- Shows success and failure messages and refreshes the account list after a successful operation.
- Inactive accounts have both actions disabled.
- Server-side safeguards remain authoritative: last-active-operator protection, active-permit assignment protection, role checks and session invalidation.
- No account creation or crew assignment controls are exposed in this increment.

**Status:** UI implementation committed to `main`; owner pull, JavaScript syntax check, full regression and browser acceptance pending. No account changes should be exercised against any real operational identities. Use synthetic demo accounts only.


## Phase 6B audit hardening — 25 December 2026

- Blocked deactivation attempts now create append-only audit events for the active-permit-assignment and last-active-operator safeguards.
- Each event records the acting operator, target account ID/name and blocking reason in the audit detail field. No PIN, hash, salt, token or other credential is recorded.
- The operator audit projection exposes detail only for these two blocked-deactivation event types; the audit UI displays and searches the safe detail.
- Added automated coverage for both blocked paths and verifies that the target account remains active.
- Implementation committed to existing `main`; owner pull, full regression and browser verification remain pending.

## Phase 6C — dynamic permit crew assignment (25 December 2026)

Implemented directly on the existing `main` branch as one complete Phase 6C delivery:

- Added operator-only candidate, current-roster and roster-replacement APIs.
- Added an operator interface inside Account Management to inspect and replace the latest permit's crew roster.
- Roster changes accept 1–20 unique account IDs and require each account to be an active crew-role account.
- Changes are permitted only in READBACK or APPROVAL. The roster is locked after operator approval.
- The existing `permit_crew` table remains authoritative for each permit; retained crew confirmation timestamps are preserved.
- Workflow parsing now uses the permit-specific assigned crew names for individual voice confirmations.
- Existing self-only confirmation enforcement and all-assigned-members completion requirement remain in place.
- Added private assignment/unassignment notifications and safe audit detail projection.
- Added `test_phase6c.py` covering roster replacement, duplicate/non-crew rejection, post-approval lock, inactive account rejection, private notifications and individual confirmation completion.

**Verification status:** implementation and test cases are committed to `main`. The owner must pull the latest main and run the complete Windows regression suite plus the Phase 6C API/browser acceptance checks before Phase 6C can be marked accepted. No local Windows test execution or browser verification is claimed here.

**Safety:** this is synthetic workflow roster management only. Assignment or confirmation status is not proof that a person is physically clear of electrical equipment. No electrical control or production integration was added.


## Phase 9 implementation — 26 December 2026

Phase 9 reporting implementation has been added directly to the existing `main` branch:

- Server-side searchable audit history with action, actor, permit and date filters plus bounded pagination.
- Chronological permit timeline endpoint with safe event projection and assigned-crew confirmation status.
- Operator activity aggregation based only on events linked to authenticated operator accounts.
- Read-only analytics for permit state totals, daily permit creation and feeder distribution.
- PDF permit-history and audit-history exports, alongside the existing CSV exports.
- Operator dashboard integration for permit timelines, audit filters, analytics, operator activity and PDF downloads.
- Transcript and credential fields remain excluded from reporting projections.
- All reports remain synthetic-data-only and are not electrical safety assessments.

**Verification status:** GitHub Actions full-suite execution is pending for this implementation commit. Owner pull, local Windows regression and browser acceptance are also pending. Phase 9 must not be marked complete until the CI run and owner verification pass.

**Safety boundary:** no permit state, production database, environment variable or electrical control behavior is changed by these reporting features. Sarvam Document AI remains postponed.
