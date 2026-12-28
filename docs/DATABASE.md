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

## Shift notes & persistence metadata (`operator_notes`, `app_meta`)

- `operator_notes` stores operator-only append-only advisory shift notes (text only — audio is never stored). `BEFORE UPDATE` and `BEFORE DELETE` triggers reject edits and deletions.
- `app_meta` stores `first_initialized_at`, `boot_count`, `last_boot_at`, and optional `last_demo_reset_at`. Startup creates missing parent directories for `LC_DB` and **never** drops or clears `permits`, `permit_crew`, `events`, `notifications`, or `operator_notes`.
- **Render hosting note:** Render's **free** web service tier has an ephemeral container filesystem — every deploy or restart resets a relative `lc_kavach.db` back to empty. When `RENDER=true` and no persistent mount is active (`LC_PERSISTENT_DB=off`), LC Kavach surfaces an honest `EPHEMERAL` warning banner and detects vanished `ACTIVE`/`RETURNING` permits across restarts via `first_initialized_at` (`RESET` warning banner). For durable storage across redeploys on Render Starter+ with a Persistent Disk mounted at `/var/data`, set `LC_DB=/var/data/lc_kavach.db` and `LC_PERSISTENT_DB=on`.
- **Flag-gated demo reset (`LC_ALLOW_DEMO_RESET=off` default):** `POST /api/operator/demo-reset` (operator-only) marks open synthetic permits (`READBACK`/`APPROVAL`/`ACTIVE`/`RETURNING`) as `CANCELLED` while preserving every permit, crew, and append-only audit row and recording a `demo_reset` audit event.
