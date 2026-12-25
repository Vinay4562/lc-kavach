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
