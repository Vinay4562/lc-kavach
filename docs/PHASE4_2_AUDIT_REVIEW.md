# Phase 4.2 audit review — session-expiry polling

## Finding

The operator dashboard refreshes automatically every five seconds. The shared browser API helper previously called the server on every poll even after a `401` response had already caused the user to be returned to the login screen. The old bearer token had been cleared, but the polling timer remained active. Each subsequent poll therefore sent another unauthenticated request.

The server correctly rejected those requests and appended `unauthenticated` security events. The repeated rows were therefore consistent with stale-page polling after session expiry; they were not evidence by themselves of repeated human login attempts.

## Change

`static/auth.js` now latches the client into an expired-session state after the first `401`. Further calls through the shared API helper fail locally and do not reach the server. A successful login resets the latch. This preserves the first security event while preventing a background timer from repeatedly generating identical unauthenticated events.

The append-only audit log is not modified, deleted, or compacted. Existing security evidence remains intact.

## Negative and security test coverage

The existing automated tests cover:
- missing bearer token and role restrictions;
- session expiry and invalid session handling;
- crew account cannot submit another crew member's spoken identity;
- missing own name, question form, and negated phrase do not confirm;
- duplicate confirmation does not count twice;
- crew status is private to the authenticated crew account;
- confirmation is rejected when the return workflow is not pending;
- complete synthetic permit return and audit visibility.

## Verification boundary

- Browser JavaScript syntax check: passed.
- Backend suite in this build environment: 82 passed when excluding `test_phase3a.py`, which requires the real Sarvam SDK wire contract. A temporary import stub was used only to collect the remaining tests; it was removed and is not included in the package.
- `test_phase3a.py` was not verified here because the real `sarvamai` SDK is not installed in this environment. Run the full suite on the user's Windows virtual environment where Sarvam SDK 0.1.52 is installed.
- Browser-level expiry/polling behavior still requires a local manual check: allow the operator session to expire, confirm the login screen appears, then wait at least 15 seconds. No new `unauthenticated` rows should appear after the first 401 for that stale page. Sign in again and confirm dashboard polling resumes.

## Safety

This change only affects local browser polling after authentication failure. It does not change permit transitions, crew confirmation rules, database records, provider calls, deployment settings, or production systems.
