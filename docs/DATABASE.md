# Database (SQLite)

Tables: feeders, users, permits, permit_crew, events, sessions. Schema is in store.py. All data is synthetic.

- Each transition and its event are written in one transaction
- events rejects UPDATE and DELETE
- Times are UTC (ISO 8601)
- Ended permits are kept (RETURNED, MISMATCH, CANCELLED, REJECTED)
- actor_id is the logged-in user; Phase 1 rows have none

## Notifications (Phase 5A)

The `notifications` table stores per-user workflow notifications with optional permit association, kind, safe display title/message, UTC creation time and nullable read time. An index supports per-user chronological retrieval. Notification records are created transactionally with the corresponding authenticated workflow event. Each user can list and mark only their own notifications as read.

## Account lifecycle (Phase 6A)

The `users.active` column is added through an idempotent SQLite schema upgrade with a default of 1, preserving existing account IDs, PIN hashes, salts and permit history. Deactivation invalidates sessions and prevents login. PIN reset replaces the salted scrypt hash, clears lockout state and invalidates sessions. Successful administrative actions and blocked deactivation attempts are appended to the immutable `events` audit log. Blocked deactivation detail identifies the target account and reason; no credentials are recorded and no historical permit or crew rows are rewritten.

## Dynamic crew assignment (Phase 6C)

The existing `permit_crew` table is the authoritative roster for each permit. Operator roster replacement is permitted only in READBACK or APPROVAL, validates unique active crew-role accounts, and preserves per-member `cleared_at` records for retained members. Added and removed members are recorded in an append-only audit event and receive private notifications. Historical permits and their roster records are not rewritten. Confirmation rules use the latest permit's assigned names rather than treating the global demo roster as authoritative.
