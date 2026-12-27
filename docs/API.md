# API

All except the pages, /auth.js and /login need `Authorization: Bearer <token>`.

| Method and path | Role |
| --- | --- |
| POST /login (name, pin) | Anyone |
| POST /logout | Any logged in |
| GET /status | Any logged in |
| POST /voice (audio) | Lineman, Crew |
| POST /clear | Crew (self only) |
| POST /decide/approve or reject | Operator |

Errors: 413 too large, 415 invalid audio, 400, 401 not logged in or expired, 403 not allowed, 409 nothing waiting, 422 bad login body, 429 locked or rate limited, 502 speech, 503 database.

## Operator reporting API (read-only)

| Method and path | Role | Purpose |
| --- | --- | --- |
| GET /api/operator/permits?limit=100 | Operator | Permit history; limit is clamped to 1–500 |
| GET /api/operator/feeders | Operator | Feeder workflow overview; not a charge-safety assessment |
| GET /api/operator/audit?q=&action=&actor=&permit_id=&from_date=&to_date=&limit=100&offset=0 | Operator | Server-filtered, paginated audit projection; transcript and credential fields are excluded |
| GET /api/operator/reports/summary | Operator | Synthetic permit-state and audit totals |
| GET /api/operator/reports/permits.csv | Operator | CSV permit export |
| GET /api/operator/reports/audit.csv | Operator | CSV audit export |
| GET /api/operator/permits/{permit_id}/timeline | Operator | Chronological permit events and assigned-crew confirmation projection |
| GET /api/operator/reports/operator-activity?from_date=&to_date=&limit=100 | Operator | Aggregated operator event counts and latest activity |
| GET /api/operator/reports/analytics?from_date=&to_date= | Operator | Permit-state totals, daily permit trend, feeder distribution and audit totals |
| GET /api/operator/reports/permits.pdf | Operator | PDF permit-history export |
| GET /api/operator/reports/audit.pdf | Operator | PDF audit-history export |

These endpoints are read-only. They do not approve, return, clear, switch, isolate, test, earth, or energize equipment. All data is synthetic.

## Notifications API (Phase 5A)

| Method and path | Role | Purpose |
| --- | --- | --- |
| GET /api/notifications?limit=50 | Any authenticated role | Return only the caller's notifications and unread count; limit is clamped to 1–100 |
| POST /api/notifications/{id}/read | Any authenticated role | Mark one of the caller's own notifications as read |

Notification ownership is enforced by the authenticated session. Attempts to access another user's notification return 404. Notification creation is part of the same SQLite transaction as the successful workflow event; if notification persistence fails, the workflow transaction rolls back. Notifications are informational and never change permit state.

## Notifications UI (Phase 5B)

The shared authenticated header provides a notification control for lineman, operator and crew accounts. It displays the caller's unread count, opens a recent notification list, and allows the caller to mark individual notifications as read. The UI refreshes the list every 15 seconds while the session is active and stops polling/removes the panel on logout or session expiry. The API remains the source of truth for ownership and read state; the client does not infer or change permit state. Notification content is rendered as text, not trusted HTML.

## Operator account lifecycle API (Phase 6A)

| Method and path | Role | Purpose |
| --- | --- | --- |
| GET /api/operator/users | Operator | List account IDs, names, roles and active status only |
| POST /api/operator/users/{id}/deactivate | Operator | Deactivate an account and invalidate its sessions |
| POST /api/operator/users/{id}/pin (pin) | Operator | Reset an active account PIN and invalidate its sessions |

The account list never returns PINs, salts, PIN hashes, lockout details or session tokens. PINs must contain 6–12 digits. The last active operator cannot be deactivated. Accounts attached as holder or crew to an active permit cannot be deactivated. Successful administrative actions and blocked deactivation attempts are recorded in the append-only audit event table. Blocked events identify the target account and blocking reason without recording credentials. Deactivated accounts cannot log in or continue using existing sessions. Account creation and editable crew assignment are intentionally deferred until the workflow can use dynamic crew rosters safely.

## Dynamic permit crew assignment (Phase 6C)

| Method and path | Role | Purpose |
| --- | --- | --- |
| GET /api/operator/crew-candidates | Operator | List crew accounts and active status |
| GET /api/operator/permit-crew | Operator | Read the latest permit's assigned roster and individual confirmation status |
| PUT /api/operator/permit-crew (account_ids) | Operator | Replace the latest permit's roster before approval |

The assignment endpoint accepts 1–20 unique account IDs. Every selected account must exist, have the crew role and be active. Roster changes are allowed only while the latest permit is in READBACK or APPROVAL. The existing permit_crew records remain the source of truth for individual confirmations; a removed member cannot confirm that permit. The return workflow still requires every currently assigned member to confirm individually. Assignment changes are audited and added/removed members receive private notifications. No assignment operation changes permit state or indicates field clearance.


## Phase 9 reporting implementation

Audit search is performed on the server and supports free-text, action, actor, permit ID and inclusive date filters. Results are ordered newest-first and return a bounded page with total count, limit and offset. Dates must use YYYY-MM-DD; invalid or reversed date ranges return HTTP 422.

Permit timelines return the permit projection, its recorded event sequence and assigned crew confirmation timestamps. Raw voice transcripts are never returned. Operator activity is derived only from audit events with an authenticated operator actor ID. Analytics provide permit state counts, daily creation totals, feeder distribution and date-bounded audit counts.

PDF and CSV exports are read-only projections. PDF reports contain synthetic demonstration records only. These endpoints do not change permit state and do not provide an electrical safety assessment, clearance, switching instruction or authorization to operate equipment.

## Sarvam Token Factory & Prism notes

- `POST /voice` and `POST /api/operator/ai-summary` call **Sarvam-105B via Token Factory Chat Completions V2** (`POST /v2/chat/completions`, sharing `SARVAM_API_KEY`).
- `prism_check.py` calls **Sarvam Prism** (`POST /v2/systemone`) when `LC_PRISM_ENABLED=on` (default `off` in code; enabled by owner on Render for demo). It can only block ambiguous/negated requests (never approve/confirm/return); deterministic rules remain authoritative; audit logs verdict and coarse probability bands (`content=not_stored`); errors/timeouts fall back to the existing deterministic + 105B path. Live-verified by owner on 27 December 2026 across 4 synthetic voice cases.
