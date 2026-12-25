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
| GET /api/operator/audit?limit=250 | Operator | Audit projection without transcript or credential fields; limit is clamped to 1–1000 |
| GET /api/operator/reports/summary | Operator | Synthetic permit-state and audit totals |
| GET /api/operator/reports/permits.csv | Operator | CSV permit export |
| GET /api/operator/reports/audit.csv | Operator | CSV audit export |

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
