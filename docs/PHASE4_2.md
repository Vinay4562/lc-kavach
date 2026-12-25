# Phase 4.2 — Individual crew voice confirmation

## Implementation

- Crew accounts receive a role-specific voice confirmation screen.
- The page reads the authenticated crew member's own status from `GET /crew-status`.
- The microphone is enabled only while the latest permit is awaiting crew confirmation.
- The crew member is instructed to speak their own name followed by `clear` (for example, `Ramesh clear`).
- Browser audio is converted to 16 kHz mono WAV and sent to the existing authenticated `/voice` endpoint.
- The existing deterministic rules require exactly one recognized crew name, a clear word, and no question, negation or cancellation.
- The authenticated session identity must match the spoken crew name. A member cannot confirm another member.
- A successful voice acknowledgment updates the crew record and append-only audit event. The page refreshes the member's own status and disables the microphone after confirmation.
- The old manual confirmation button is hidden for crew accounts. The lineman's voice workflow remains unchanged.

## Safety boundary

The account session is the authorization boundary; voice is an acknowledgment input, not identity verification. Speech recognition can be wrong, and this demo acknowledgment is not proof of physical presence, field clearance, or permission to energize. Use official utility procedures and independent field verification.

## Tests

Added deterministic tests for:
- voice confirmation by the authenticated member;
- rejection when the spoken name belongs to another crew member;
- rejection of statements missing the crew member's name;
- rejection of questions and negated acknowledgments;
- successful confirmation only after a valid own-name plus clear phrase.

These tests exercise the backend rules with synthetic transcripts. They do not replace a live microphone/Saaras test.
