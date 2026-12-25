# Database (SQLite)

Tables: feeders, users, permits, permit_crew, events, sessions. Schema is in store.py. All data is synthetic.

- Each transition and its event are written in one transaction
- events rejects UPDATE and DELETE
- Times are UTC (ISO 8601)
- Ended permits are kept (RETURNED, MISMATCH, CANCELLED, REJECTED)
- actor_id is the logged-in user; Phase 1 rows have none


## Notifications (Phase 5A)

The `notifications` table stores per-user workflow notifications with optional permit association, kind, safe display title/message, UTC creation time and nullable read time. An index supports per-user chronological retrieval. Notification records are created transactionally with the corresponding authenticated workflow event. Each user can list and mark only their own notifications as read.
