# Phase 11 — Authorization Matrix

Every HTTP route in `app.py` enforces authentication and role checks on the server via `Depends(require(...))` (except public HTML/JS assets and `POST /login`).

Authentication supports:
- **Browser UI**: `HttpOnly; SameSite=Strict` (`Secure` on HTTPS) `lc_session` cookie + `X-CSRF-Token` double-submit header matching `lc_csrf` on all `POST`/`PUT`/`PATCH`/`DELETE` requests.
- **API / Automated tests**: `Authorization: Bearer <token>` (strict `Bearer` scheme required; invalid schemes return `401`).
- **Cross-site defense**: State-changing requests (`POST`, `PUT`, `PATCH`, `DELETE`) with cross-site `Sec-Fetch-Site` or mismatched `Origin` return `403`.

| Endpoint | Method | Auth Required | Allowed Roles | Unauthenticated | Wrong Role / CSRF Fail | Notes |
|---|---|---|---|---:|---:|---|
| `/` | GET | No | Public | `200` | — | Serves `static/index.html`; login screen hides workspace until `/api/session` succeeds |
| `/operator` | GET | No | Public | `200` | — | Serves `static/operator.html`; login screen hides workspace until `/api/session` succeeds |
| `/auth.js` | GET | No | Public | `200` | — | Serves `static/auth.js` (`Cache-Control: no-cache`) |
| `/login` | POST | No (Same-Origin) | Public (active account + valid PIN) | `401` on invalid PIN/user, `429` on lockout/rate limit | `403` on cross-origin | Rotates prior `lc_session` cookie; sets `lc_session` (`HttpOnly`) & `lc_csrf` |
| `/api/session` | GET | Yes | `lineman`, `operator`, `crew` | `401` | — | Returns `{name, role, expires_in, csrf_token}` only; never returns raw session token |
| `/logout` | POST | Yes (or cookie w/ CSRF) | `lineman`, `operator`, `crew` | `401` (clears cookies) | `403` on missing/bad CSRF cookie | Deletes server session row and clears both cookies |
| `/status` | GET | Yes | `lineman`, `operator`, `crew` | `401` | — | Returns current workflow state (`feeder`, `section`, `state`, and `cleared` in `RETURNING`/`RETURNED`); frontend hides `cleared` from crew UI |
| `/crew-status` | GET | Yes | `crew` | `401` | `403` | Strictly private: authenticated crew member's own confirmation status only |
| `/api/field/overview` | GET | Yes | `lineman`, `operator`, `crew` | `401` | — | Read-only confirmation + feeder overview (`REJECTED`/`MISMATCH` preserved); crew receives aggregate `confirmed/total` + own record only (never other crew members' names/timestamps) |
| `/voice` | POST | Yes (+ CSRF if cookie) | `lineman`, `crew` | `401` | `403` | Server enforces holder/crew identity rules (`named - {name}` denied, crew cannot request/cancel/start return, lineman cannot confirm for crew) |
| `/clear` | POST | Yes (+ CSRF if cookie) | `crew` | `401` | `403` (`409` if not `RETURNING`) | Assigned crew member confirms self only; unassigned crew returns `403` |
| `/dashboard` | GET | Yes | `operator` | `401` | `403` | Read-only snapshot; excludes raw transcripts and credentials |
| `/decide/{action}` | POST | Yes (+ CSRF if cookie) | `operator` | `401` | `403` (`409` if invalid state/action) | Only `approve` or `reject` on `APPROVAL`; repeated actions return `409` |
| `/api/notifications` | GET | Yes | `lineman`, `operator`, `crew` | `401` | — | Strictly scoped to caller's `user_id` |
| `/api/notifications/{id}/read` | POST | Yes (+ CSRF if cookie) | `lineman`, `operator`, `crew` | `401` | `404` for other user's ID | Enforces ownership (`AND user_id=?`) |
| `/api/operator/users` | GET | Yes | `operator` | `401` | `403` | Returns `id`, `name`, `role`, `active` only; no PINs/hashes/salts/tokens |
| `/api/operator/users/{id}/deactivate` | POST | Yes (+ CSRF if cookie) | `operator` | `401` | `403` (`409` if protected) | Blocks last active operator and accounts on active permits; invalidates sessions; audited |
| `/api/operator/users/{id}/pin` | POST | Yes (+ CSRF if cookie) | `operator` | `401` | `403` (`422` bad PIN, `409` inactive) | 6–12 digits required; invalidates sessions; clears lockout; PIN never logged/returned |
| `/api/operator/crew-candidates` | GET | Yes | `operator` | `401` | `403` | Lists crew accounts and active status |
| `/api/operator/permit-crew` | GET | Yes | `operator` | `401` | `403` | Latest permit roster and individual confirmation timestamps |
| `/api/operator/permit-crew` | PUT | Yes (+ CSRF if cookie) | `operator` | `401` | `403` (`409` after approval, `422` invalid IDs) | Editable only in `READBACK`/`APPROVAL`; body capped at 10 KB; active crew only |
| `/api/operator/permits` | GET | Yes | `operator` | `401` | `403` | Read-only permit history (limit clamped 1–500) |
| `/api/operator/permits/{id}/timeline` | GET | Yes | `operator` | `401` | `403` (`422` if `< 1`, `404` if missing) | Chronological events without raw transcripts |
| `/api/operator/feeders` | GET | Yes | `operator` | `401` | `403` | Workflow counts only (`charge_safety=NOT_ASSESSED_BY_THIS_PROTOTYPE`) |
| `/api/operator/audit` | GET | Yes | `operator` | `401` | `403` (`422` invalid bounds/dates) | Parameterized server-filtered audit projection; LIKE wildcards escaped; no transcripts |
| `/api/operator/reports/summary` | GET | Yes | `operator` | `401` | `403` | Read-only synthetic totals |
| `/api/operator/reports/analytics` | GET | Yes | `operator` | `401` | `403` (`422` invalid dates) | Read-only date-bounded analytics |
| `/api/operator/reports/operator-activity` | GET | Yes | `operator` | `401` | `403` (`422` invalid bounds/dates) | Aggregated operator audit event counts |
| `/api/operator/reports/permits.csv` | GET | Yes | `operator` | `401` | `403` (`429` rate limit) | CSV formula-neutralized export; fixed filename; `no-store` |
| `/api/operator/reports/audit.csv` | GET | Yes | `operator` | `401` | `403` (`429` rate limit) | CSV formula-neutralized export; no transcripts; fixed filename; `no-store` |
| `/api/operator/reports/permits.pdf` | GET | Yes | `operator` | `401` | `403` (`429` rate limit) | HTML/XML-escaped ASCII-sanitized PDF export; fixed filename; `no-store` |
| `/api/operator/reports/audit.pdf` | GET | Yes | `operator` | `401` | `403` (`429` rate limit) | HTML/XML-escaped ASCII-sanitized PDF export; no transcripts; fixed filename; `no-store` |
| `/api/operator/translation/config` | GET | Yes | `operator` | `401` | `403` | Disabled by default (`LC_MAYURA_ENABLED=off`) |
| `/api/operator/translate` | POST | Yes (+ CSRF if cookie) | `operator` | `401` | `403` (`422` bad enums, `429` rate limit, `503` disabled) | Text not persisted; audits `mayura_translation_completed` (`content=not_stored`) |
| `/api/operator/ai-summary/config` | GET | Yes | `operator` | `401` | `403` | Disabled by default (`LC_OPERATOR_AI_SUMMARY_ENABLED=off`) |
| `/api/operator/ai-summary` | POST | Yes (+ CSRF if cookie) | `operator` | `401` | `403` (`429` rate limit, `503` disabled/unavailable) | Read-only bounded snapshot; strict schema + grounding validation |
| `/api/operator/document-ai/config` | GET | Yes | `operator` | `401` | `403` | Disabled by default (`LC_DOCUMENT_AI_ENABLED=off`); returns limits and languages |
| `/api/operator/document-ai/sample/{kind}` | GET | Yes | `operator` | `401` | `403` (`404` invalid kind) | Watermarked synthetic demo PDF (`matching` or `mismatch`); `no-store` |
| `/api/operator/document-check` | POST | Yes (+ CSRF if cookie) | `operator` | `401` | `403` (`413`/`415`/`422` upload fail, `429` rate limit, `503` disabled) | Magic-byte checked in-memory upload; never changes permit state; audits metadata only (`content=not_stored`) |

Note: FastAPI OpenAPI docs (`/docs`, `/redoc`, `/openapi.json`) are intentionally disabled (`docs_url=None, redoc_url=None, openapi_url=None`).
