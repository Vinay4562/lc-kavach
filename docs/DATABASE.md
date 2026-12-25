# Database (SQLite)

Tables: feeders, users, permits, permit_crew, events, sessions. Schema is in store.py. All data is synthetic.

- Each transition and its event are written in one transaction
- events rejects UPDATE and DELETE
- Times are UTC (ISO 8601)
- Ended permits are kept (RETURNED, MISMATCH, CANCELLED, REJECTED)
- actor_id is the logged-in user; Phase 1 rows have none
