# Phase 4.1 — Crew confirmation UX and audit clarity

## Changes

- Split the voice workspace by authenticated role.
- Lineman accounts retain the voice assistant and see explicit guidance that crew members must sign in individually.
- Crew accounts receive a dedicated personal confirmation screen.
- Added `GET /crew-status`, protected by the `crew` role. It returns only the authenticated user's own confirmation state for the latest permit.
- `POST /clear` now returns the authenticated user's confirmation status and timestamp.
- The crew UI checks its status on entry, disables repeat confirmation after success, and preserves the success state across refreshes.
- Operator dashboard shows individual confirmation timestamps, a clearer crew count, and human-readable audit labels and descriptions.
- Dashboard response continues to omit raw transcripts. The underlying append-only audit records are not rewritten.

## Security properties

- A lineman cannot confirm for a crew member by speaking that person's name.
- A crew account cannot inspect another crew member's confirmation state through `/crew-status`.
- Crew confirmation still requires an authenticated crew session and explicit action.
- Voice recognition and account login are not proof of physical field clearance.
- No switching, isolation, testing, earthing, energization or real utility integration is introduced.

## Tests

Added API tests for:
- unauthenticated and wrong-role access to `/crew-status`;
- empty/no-permit crew status;
- own confirmation state before and after submission;
- isolation between Ramesh and Suresh status views;
- duplicate confirmation not being counted as another crew member;
- confirmation status included in the full synthetic lifecycle test.

Isolated local result: **88 passed, 1 deselected**. The deselected Sarvam SDK wire-contract test requires the actual SDK environment. Live speech recognition and text-to-speech are not covered by this isolated suite.
