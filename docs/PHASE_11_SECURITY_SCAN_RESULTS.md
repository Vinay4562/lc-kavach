# Phase 11 — Security Scan Results

Date: 2026-12-27  
Repository: `D:\Projects\lc-kavach` (branch `main`)  
No secret values are included in this report.

## 1. Gitleaks (`8.30.1`)

| Scan | Scope | Result | Notes |
|---|---|---|---|
| `gitleaks git . --redact` | 107 commits (`~551 KB`) | **0 leaks found** | Full Git history clean |
| `gitleaks dir . --redact` | Working directory (`~56.5 MB`, includes local `.env`) | **1 redacted match** | Rule `generic-api-key` in gitignored local `.env` line 1 (expected local `SARVAM_API_KEY`; `.env` is ignored by `.gitignore:1` and never printed or modified) |

## 2. Bandit (`1.9.4`, isolated scratch venv)

Command scope: `app.py`, `auth.py`, `check_sarvam.py`, `extraction.py`, `manage.py`, `operator_summary.py`, `reporting.py`, `rules.py`, `security.py`, `store.py`, `translation.py`.

- **Before Phase 11 fix**: 12 findings (`11` Medium `B608`, `1` Low `B406`).
- **After Phase 11 fix**: **11 findings (`11` Medium `B608`, `0` Low, `0` High)**.
  - **Resolved (`B406`)**: `reporting.py` replaced `xml.sax.saxutils.escape` with stdlib `html.escape(..., quote=True)`.
  - **Manually reviewed false positives (`11 × B608`)**:
    - `auth.py:73, 257, 268`: `marks = ",".join("?" for _ in ...)` constructs literal `?,?,?` placeholder lists only; all values are passed via bound SQLite parameter tuples.
    - `reporting.py:129, 131, 177, 191, 193, 196, 199, 204`: `where` / `clauses` are assembled strictly from hardcoded literal SQL fragments (`"date(e.created_at) >= date(?)"`, `"e.action = ?"`, etc.) and `_like_pattern()` binds all user strings with `? ESCAPE '\\'`.

No `# nosec` suppressions were added blindly; all findings were audited line-by-line.

## 3. pip-audit (`2.10.1`, isolated scratch venv)

Scanned against `pip freeze` from `.venv` (`--no-deps --disable-pip`, 32 installed packages including `requirements.txt` and `requirements-dev.txt`).

| Package | Version | Advisory | Fix Versions | Assessment |
|---|---|---|---|---|
| `pillow` (transitive via `reportlab 4.5.1`) | `13.0.0` | `CVE-2026-137940` (`GHSA-rr9w-vmjp-9cg9`) | None published (`[]`) | `ImageMath` `INT32_MIN / -1` and `INT32_MIN % -1` divide overflow on crafted mode-`I` TIFFs. LC Kavach generates text-only PDF tables with ReportLab, never imports `PIL`/`ImageMath`, and accepts no image uploads. Status: **Accepted / monitor upstream**. |

No other known vulnerabilities were reported across `fastapi`, `uvicorn`, `python-multipart`, `python-dotenv`, `sarvamai`, `reportlab`, `starlette`, `pydantic`, `httpx`, `pytest`, or transitive packages.

## 4. Environment & Secrets Verification

- `git check-ignore -v .env lc_kavach.db gitleaks-report.json`: all three properly ignored.
- No actual API keys, PINs, password hashes, or raw session tokens appear in tracked files or commits.
- Local `.env` was neither read into output nor modified.
