# LC Kavach

**A multilingual voice-assisted Line Clear (LC) permit workflow prototype, with Telugu, Hindi, English and code-mixed interaction.**

## Hackathon demo — start here

- **Live demo:** [https://lc-kavach-demo.onrender.com](https://lc-kavach-demo.onrender.com)
- **Demo videos:** [Live end-to-end demo](https://youtu.be/kcvsRS0Ai_Q) · [Judge walkthrough / latest highlights](https://youtu.be/HRnb4dvsan8)
- **At a glance:** Telugu / Hindi / English (+ code-mix) · **8 Sarvam products** · **807 automated tests passing** · Synthetic demo only · Adaptive VAD mic auto-stop

**Cold-start & storage note:** The live demo runs on Render's free tier. After inactivity, the first load may take about one minute while the instance wakes up (wait and refresh if needed). Ephemeral free-tier SQLite storage resets on restart or redeploy — synthetic data only, with honest `EPHEMERAL` / `RESET` banners shown in the UI.

**Demo access:** Demo accounts use synthetic hackathon-only data. When `LC_SHOW_DEMO_PINS=on` is enabled in the demo deployment (default `off` in code; turn off after the hackathon), the sign-in pages display a compact **"Hackathon demo — synthetic data only"** card listing the current demo PINs with one-tap form-fill buttons. Actual PIN values are intentionally not published in this README.

### Judge walkthrough (5 minutes)

1. **Sign in:** Open [https://lc-kavach-demo.onrender.com](https://lc-kavach-demo.onrender.com). Demo PINs appear on the login card (`LC_SHOW_DEMO_PINS=on`) — tap **Use this demo account** next to **Demo Lineman** and sign in.
2. **Negation safety block:** Tap the mic once (auto-stops after `1.5s` silence) and say `"Feeder 2 pole 5 ki LC vaddu"` — blocked as negation (`NEGATION_OR_CANCEL`), no permit created, state stays `IDLE`.
3. **Clear LC request + read-back:** Say `"Feeder 2 pole 5 ki LC kavali"`, then confirm the exact feeder/pole read-back (`Mango (Feeder #2)`, Pole 5).
4. **Operator approval & field safety-first reply:** Tap **Switch role** → sign in as **Demo Operator** → approve the request. Return to **Demo Lineman** to see `ACTIVE` confirmed on the field side; ask `"Can I start work now?"` and verify official procedure, testing, and earthing appear **before** *"yes"*.
5. **Return, individual crew confirmations & audit:** Initiate LC return → sign in personally as **Ramesh**, **Suresh**, and **Mahesh** so each confirms clear (`0/3 → 1/3 → 2/3 → 3/3`) → **`RETURNED 3/3`** → switch to **Operator** to inspect the append-only audit trail.

**Extra advisory tools to try (Operator console / More on mobile):**
- **Dictate notes** (`dictate-v1`, live-verified 28 Dec 2026) — advisory-only shift-log voice notes; audio stays in memory only and never changes permit state.
- **Document AI** (`sarvam-vision-v1`, live-verified 26 Dec 2026) — download the built-in synthetic matching/mismatched PDF samples and run **Check document** for advisory `MATCH` / `BLOCKED` verdicts without changing permit state.
- **Languages:** Switch between **Telugu (`te-IN`)**, **Hindi (`hi-IN`)**, and **English (`en-IN`)** anytime (changes reply language only, never permit state).
- **Mobile-first web app — works in phone browser today; installable PWA/APK packaging is roadmap, no install needed for judging.**

**Sarvam products integrated (8 active products):**

| # | Sarvam product | Role in LC Kavach | Model / endpoint | Where used |
| --- | --- | --- | --- | --- |
| 1 | **Saaras v4** | Speech-to-text for Telugu, Hindi, English & code-mixed speech | `saaras:v4` (`mode=codemix`) | `app.py` (`/voice`) |
| 2 | **Bulbul v4 Flash** | Text-to-speech replies for Telugu, Hindi & English (`en-IN`, live-verified) | `bulbul:v4-flash` | `app.py` (`/voice`) |
| 3 | **Sarvam-105B** | Structured LC request extraction (advisory) + optional operator AI summary (disabled by default) | `sarvam-105b` | `extraction.py`, `operator_summary.py`, `check_sarvam.py` |
| 4 | **Token Factory** | India-hosted inference platform serving Sarvam-105B and Sarvam Prism (same `SARVAM_API_KEY` and credits) | `POST /v2/chat/completions`, `POST /v2/systemone` | `extraction.py`, `operator_summary.py`, `prism_check.py`, `check_sarvam.py` |
| 5 | **Mayura v1** | Operator-only advisory manual text translation (disabled by default) | `mayura:v1` (`POST /translate`) | `translation.py`, `app.py` (`/api/operator/translate`) |
| 6 | **Document AI** | Operator-only advisory synthetic permit-form cross-check (disabled by default) | `sarvam-vision-v1` (`/doc-ai/v1/job/*`) | `document_ai.py`, `app.py` (`/api/operator/document-check`) |
| 7 | **Sarvam Prism** | Advisory ambiguity/negation second-check (`LC_PRISM_ENABLED=off` by default in code; enabled by owner on Render for demo; can only block, never approve) | `sarvam-prism` via Token Factory Decisions API (`POST /v2/systemone`) | `prism_check.py`, `app.py` (`/voice`) |
| 8 | **Sarvam Dictate** | Operator-only advisory shift-log voice notes (`LC_DICTATE_ENABLED=off` default in code; live-verified on Render 28 Dec 2026; audio in memory only, never changes permit state) | `dictate-v1` (`POST /v2/dictate`) | `dictate_notes.py`, `app.py` (`/api/operator/dictate`) |

Hindi voice, English (`en-IN`) voice (synthesized voice input fed live to Render during the 28 December 2026 demo video capture: `saaras:v4` + `bulbul:v4-flash` `simran_en_customer`), and Mayura translation have all been live-verified. Document AI live verification with generated English synthetic 1-page PDFs completed on 26 December 2026: the matching sample returned `MATCH` at 92%–98% confidence, and the mismatched sample via the operator browser UI returned `BLOCKED` in about 7 seconds with permit state unchanged and audit `content=not_stored`. Scanned photos, handwriting, multi-page PDFs, and Telugu/Hindi/code-mixed documents have not yet been live-tested. Sarvam Prism live verification by the project owner (27 December 2026, `LC_PRISM_ENABLED=on` locally and on Render) passed 4 synthetic voice cases: clear Telugu (`"Feeder 2 pole 5 ki LC kavali"`) completed read-back, approval, and return; Telugu negation (`"Feeder 2 pole 5 ki LC vaddu"`) was blocked (`IDLE`, `"Negation / Cancelled — No permit created"`); ambiguous `"LC kavali"` was blocked (`IDLE`, `"Missing or Ambiguous Feeder/Pole"`); and Hindi negation (`"Feeder 2 pole 5 ke liye LC nahi chahiye"`) was blocked (`IDLE`, negation/cancelled message in Hindi). Audit records store only verdict and coarse probability bands (`content=not_stored`). Sarvam Dictate (product #8) was live-verified on Render on 28 December 2026: operator **Dictate notes** transcribed and saved `"Checked Mango feeder 2 and pole number 5, earthing and testing completed"`, audit logged `dictate_transcribed` and `dictate_note_saved` (`content=not_stored`), and permit state remained unchanged.

> **Safety notice:** LC Kavach is a synthetic-data-only hackathon prototype. It never switches equipment, connects to SCADA or live utility infrastructure, or replaces official Line Clear procedures, testing, earthing, or field verification. AI advises or blocks only — deterministic rules decide every state change.

## Screenshots

UI screenshots refreshed on **28 December 2026** (Apple-style frosted glassmorphism, compact operator icon header, single-row collapsible notice chips, and floating mobile bottom navigation) from the local build against an isolated synthetic SQLite database (`RENDER=true` to demonstrate the honest `EPHEMERAL` storage notice; no real utility data, credentials, PINs, or browser chrome). Optional feature flags (`LC_DOCUMENT_AI_ENABLED=on`, `LC_PRISM_ENABLED=on`, `LC_DICTATE_ENABLED=on`) were enabled locally for capture; optional flags default to `off` in code. `login-role-switch.png` was refreshed on **29 December 2026** (PIN digits masked / omitted) and `document-ai-cross-check.png` remains from the 27 December 2026 live capture.

### Field dashboard & login (desktop)

![LC Kavach Field Dashboard on desktop showing slim Temp DB and IDLE Ready notice bars, live permit status card, Telugu voice assistant, Switch role: Operator header navigation, and 3-column synthetic feeder status board](docs/images/field-dashboard-desktop.png)

*Field dashboard — Lineman (`1366×768`, `IDLE`):* Balanced frosted glass two-column desktop layout with side-by-side expandable storage/status bars, live permit details, Telugu/Hindi/English voice assistant, **`Switch role: Operator`** header navigation, and **3-across synthetic Feeder Status board** (`Lotus (Feeder #1)`, `Mango (Feeder #2)`, `Temple (Feeder #3)`).

![LC Kavach Field sign-in screen showing FIELD ACCESS badge, empty PIN field, judges demo note, and Operator sign in button](docs/images/login-role-switch.png)

*Role sign-in (`1280×720`, signed out, 29 Dec masked capture):* Consistent **`FIELD ACCESS`** branding, empty PIN field, **`Operator sign in →`** placed right below **Sign in →** (visible above the fold on mobile too), and the optional **`Hackathon demo`** card (demo PINs masked in this screenshot).

### Operator Console & live Sarvam Document AI cross-check (desktop)

![LC Kavach Operator Permit command center showing 10 horizontal tabs including Dictate notes, Switch role: Field link, single-row notice chips, colorful KPI cards, APPROVAL latest permit with Prism check enabled, and pending crew confirmations](docs/images/operator-console-desktop.png)

*Operator Console — Overview (`1366×768`, `APPROVAL` permit):* **`Switch role: Field`** button, single-row full-text notice strip (`SYNTHETIC` · `EPHEMERAL` · `APPROVAL`), all **10 horizontal operator tabs** (including **`Dictate notes`**), colorful accent KPI cards, `Latest permit` card (with advisory Prism status enabled), and all 3 crew confirmations.

![LC Kavach Document AI cross-check showing a live sarvam-vision-v1 BLOCKED verdict comparing a synthetic mismatched PDF against Permit #1 Mango Feeder #2 Pole 5](docs/images/document-ai-cross-check.png)

*Document AI cross-check (`1366×960`, live `sarvam-vision-v1`, 27 Dec capture):* Uploading the built-in synthetic mismatched 1-page English PDF against `Permit #1` (`Mango #2, Pole 5, ACTIVE`) produced **`Verdict: BLOCKED`** with field-level `MISMATCH` (`97%` Feeder, `98%` Pole/Section), `MATCH` (`98%` Date), and `ADVISORY` results — without changing permit state or storing uploaded document content.

### Compact mobile experience (`375×812`)

<table>
  <tr>
    <td align="center" width="33%">
      <img src="docs/images/field-dashboard-mobile.png" width="250" alt="Lineman mobile view at 375x812 showing compact top-right Alerts, Switch role, and Log out icon buttons, side-by-side Temp DB and IDLE Ready chips, Telugu language selector, Tap to talk microphone button, and 5-tab floating frosted bottom navigation bar"><br>
      <sub><b>Field mobile (`IDLE`)</b><br>Top-right <b>Alerts / Switch / Logout</b> icon row matching Operator, side-by-side <b>Temp DB · IDLE Ready</b> chips, full <b>Tap to talk</b> mic above the 5-tab floating nav.</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/images/operator-mobile-bottom-nav.png" width="250" alt="Operator mobile Overview at 375x812 with compact top-right icon buttons, single-row notice chips, colorful KPI tiles, Approve and Reject actions, Crew confirmations, and floating bottom navigation bar"><br>
      <sub><b>Operator mobile — Overview</b><br>Top-right <b>Alerts / Switch / Logout</b> icon row, corner refresh icon, single-row chips (<b>Synthetic · Temp DB · #1 Review</b>), <b>Approve/Reject</b> + crew visible above floating nav.</sub>
    </td>
    <td align="center" width="33%">
      <img src="docs/images/operator-mobile-more-sheet.png" width="250" alt="Operator mobile More bottom drawer listing Audit log, Reports, Account management, Mayura translation, AI summary, Document AI, and Dictate notes with descriptions"><br>
      <sub><b>Operator mobile — More drawer</b><br>One-tap access to <b>Audit log</b>, <b>Reports</b>, <b>Account management</b>, <b>Mayura</b>, <b>AI summary</b>, <b>Document AI</b>, and <b>Dictate notes</b>.</sub>
    </td>
  </tr>
</table>

## 1. What LC Kavach is

LC Kavach helps demonstrate a safer communication workflow around an LC permit by requiring clear, matching information and explicit human actions at each stage.

**Project principle:** No line gets charged while someone may still be on it, checked in the language the crew speaks.

The prototype supports Telugu, Hindi, English and code-mixed speech. Speech and language models help interpret a request, but **deterministic application rules control permit state changes**. AI output cannot approve, return or otherwise advance a permit.

### Intended demo roles

- **Lineman:** requests an LC, confirms the feeder/section read-back and initiates the return workflow.
- **Operator:** reviews the request and explicitly approves or rejects it; views synthetic permit and audit information.
- **Crew member:** signs in with their own demo account and records their own return acknowledgment.

All names, feeder identifiers, pole/section values and accounts are synthetic.

## 2. Implemented workflow

The current single-permit prototype uses these states:

`IDLE → READBACK → APPROVAL → ACTIVE → RETURNING → RETURNED`

1. The lineman submits a Telugu, Hindi, English or code-mixed voice request.
2. The application transcribes the audio and checks the request with deterministic parsing and, when enabled, Sarvam-105B structured extraction served via Token Factory Chat Completions V2 (`POST /v2/chat/completions`).
3. The application asks for a feeder/section read-back. A mismatch, missing value, ambiguous feeder or conflicting interpretation is blocked.
4. An authenticated operator must explicitly approve or reject the request.
5. The lineman initiates the return workflow.
6. Each crew member signs in separately and confirms their own status. One account cannot confirm on behalf of another.
7. The workflow reaches `RETURNED` only after all assigned demo crew members have individually confirmed.

Questions, negations, silence and unclear speech must not be treated as positive confirmation. A voice saying another person's name is not authentication.

## 3. Technology

| Area | Technology |
| --- | --- |
| Backend/API | Python, FastAPI, Uvicorn |
| Workflow and safety rules | Deterministic Python state machine (`rules.py`) |
| Persistence | SQLite, transactional updates and append-only audit events |
| Authentication | PIN login, salted scrypt hashes, hashed session tokens and role checks |
| Speech-to-text | Sarvam Saaras v4, code-mixed mode, Telugu (`te-IN`), Hindi (`hi-IN`), or English (`en-IN`) locale |
| Inference platform | Sarvam Token Factory (India-hosted GPU inference serving Sarvam-105B via `POST /v2/chat/completions`; same API key and credits) |
| Structured request extraction | Sarvam-105B via Token Factory Chat Completions V2 (`POST /v2/chat/completions`) |
| Operator workflow summary | Sarvam-105B via Token Factory Chat Completions V2 (`POST /v2/chat/completions`), advisory-only and disabled by default |
| Operator text translation | Sarvam Mayura v1, advisory-only and disabled by default |
| Operator document cross-check | Sarvam Document AI (`sarvam-vision-v1`), advisory-only and disabled by default |
| Operator voice notes (shift log) | Sarvam Dictate (`POST /v2/dictate`, `dictate-v1`), advisory-only, flag-gated (`LC_DICTATE_ENABLED=off` default; live-verified on Render 28 Dec 2026) |
| Text-to-speech | Sarvam Bulbul v4 Flash (Telugu, Hindi, and English `en-IN` voices) |
| Browser UI | HTML, CSS and JavaScript under `static/` |
| Tests | pytest, FastAPI TestClient and mocked provider tests |

### Sarvam configuration

The current defaults documented and exercised by the project are:

- **Speech-to-text:** `saaras:v4`, `mode=codemix`, with `language_code=te-IN`, `hi-IN`, or `en-IN` selected for Telugu, Hindi, or English (India) input.
- **Text-to-speech:** `bulbul:v4-flash`, with `language_code=te-IN`, `hi-IN`, or `en-IN`. The documented Telugu speaker default is `kavitha_te_conversation`; Hindi is `aparna_hi_customer`; English (`en-IN`) is `simran_en_customer` (live-verified on Render via synthesized voice input on 28 December 2026; human-mic accent/noise testing pending).
- **Structured extraction & operator AI summary:** `sarvam-105b` served through **Sarvam Token Factory** Chat Completions V2 (`POST /v2/chat/completions`, SDK `client.chat.completions_v2`). Uses the same `SARVAM_API_KEY` and credits; no separate Token Factory key is needed.
- **Sarvam Prism advisory ambiguity/negation check:** `sarvam-prism` via Token Factory Decisions API (`POST /v2/systemone`, SDK `client.decisions.create`). Flag-gated with `LC_PRISM_ENABLED=off` by default in code (enabled by the owner on Render for the demo); can only block, never approve/confirm/return.
- **Translation:** `mayura:v1` through the Sarvam text-translation API, exposed in the authenticated operator dashboard as an advisory translation tool.
- **Document AI cross-check:** `sarvam-vision-v1` through `client.doc_ai.extract` (`/doc-ai/v1/`), exposed in the operator dashboard **Document AI** tab as an advisory-only cross-check against the active/pending synthetic permit (`LC_DOCUMENT_AI_ENABLED=off` by default).
- **Dictate shift-log voice notes:** `POST /v2/dictate` through `client.dictate.transcribe` (`dictate-v1`), exposed in the operator dashboard **Dictate notes** tab (and mobile **More** drawer) for advisory, editable, append-only shift notes with substation domain vocabulary (`LC_DICTATE_ENABLED=off` by default in code; live-verified on Render 28 December 2026). Audio is processed strictly in memory and never stored; notes never modify LC permit state.

The Sarvam API key is read server-side from `SARVAM_API_KEY`. Never put it in browser code, commit it, paste it into an issue, or share it in screenshots. Live provider calls use API credits.

See [Sarvam integration notes](docs/SARVAM.md) for request settings and known limitations.

## 4. Repository layout

```text
lc-kavach/
├── app.py                 # FastAPI routes, voice pipeline and API responses
├── auth.py                # PIN authentication, sessions and role checks
├── rules.py               # Deterministic parsing and permit state machine
├── extraction.py          # Sarvam-105B (via Token Factory) structured extraction and validation
├── operator_summary.py    # Sarvam-105B (via Token Factory) advisory operator summary and classification guards
├── personality.py         # Deterministic Telugu/Hindi/English identity, refusal, congrats & sorry templates
├── prism_check.py         # Sarvam Prism advisory ambiguity/negation check (LC_PRISM_ENABLED=off default in code; enabled on Render demo)
├── translation.py         # Mayura advisory translation wrapper
├── document_ai.py         # Sarvam Document AI (sarvam-vision-v1) advisory cross-check
├── dictate_notes.py       # Sarvam Dictate (POST /v2/dictate) operator-only advisory shift-log notes
├── store.py               # SQLite persistence and audit events
├── security.py            # Security helpers
├── reporting.py           # Operator reporting projections and exports
├── manage.py              # Creates/resets synthetic demo PINs
├── check_sarvam.py        # Six live 105B checks; uses no permit database
├── static/
│   ├── index.html         # Lineman and crew field interface
│   ├── operator.html      # Operator dashboard
│   └── auth.js            # Shared browser authentication behavior
├── docs/                  # Product, architecture, API, security and phase notes
├── test_*.py              # Automated unit and API tests
├── requirements.txt       # Runtime dependencies
├── requirements-dev.txt   # Test dependencies
├── .env.example           # Environment-variable template; no real key
└── .gitignore             # Excludes local secrets and generated data
```

## 5. Requirements

- Windows 11, macOS or Linux
- Python 3.11+ recommended; the project has been exercised on Python 3.13
- Internet access for live Sarvam STT, TTS and extraction calls
- A Sarvam API subscription key for live voice/model features
- A modern browser with microphone permission for voice interaction

The deterministic workflow and automated tests can be exercised without making live Sarvam requests by using the test suite and mocked provider fixtures.

## 6. Local setup

### Windows PowerShell

Run from the repository root:

```powershell
cd D:\Projects\lc-kavach

# Create and activate a virtual environment
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1

# Upgrade packaging tools and install dependencies
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-dev.txt

# Create the local environment file
Copy-Item .env.example .env

# Open .env in a local editor and set SARVAM_API_KEY.
# Do not paste the key into a terminal transcript or commit it.
notepad .env
```

If PowerShell blocks activation, use this only for the current terminal session:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

### macOS / Linux

```bash
cd lc-kavach
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
pip install -r requirements-dev.txt
cp .env.example .env
# Edit .env locally and set SARVAM_API_KEY; do not commit it.
```

## 7. Configure environment

The committed `.env.example` is a template only:

```dotenv
SARVAM_API_KEY=paste_your_key_here

# Mayura operator-only translation; keep disabled until explicitly enabled.
LC_MAYURA_ENABLED=off
RATE_TRANSLATE_PER_MIN=10

# Hindi Bulbul v4 Flash voice (used when Hindi is selected in the field UI).
TTS_HI_SPEAKER=aparna_hi_customer

# English Bulbul v4 Flash voice (used when English (India) is selected in the field UI).
TTS_EN_SPEAKER=simran_en_customer

# Operator AI summary (Sarvam-105B). Keep disabled until explicitly enabled.
LC_OPERATOR_AI_SUMMARY_ENABLED=off
RATE_OPERATOR_AI_SUMMARY_PER_MIN=3

# Sarvam Document AI advisory cross-check (sarvam-vision-v1). Keep disabled until explicitly enabled.
LC_DOCUMENT_AI_ENABLED=off
RATE_DOCUMENT_PER_MIN=10
MAX_DOCUMENT_BYTES=5000000
MAX_DOCUMENT_PAGES=5
DOCUMENT_AI_MIN_CONFIDENCE=0.6
DOCUMENT_AI_POLL_TIMEOUT_SECONDS=45
```

Set the real value only in your ignored local `.env` file. **No new environment variable is needed for Token Factory** — the existing `SARVAM_API_KEY` covers `POST /v2/chat/completions` as well as STT, TTS, Mayura, Document AI, and Prism.

Optional settings documented by the application include:

| Variable | Purpose |
| --- | --- |
| `LC_DB` | SQLite database path; defaults to `lc_kavach.db` (set `/var/data/lc_kavach.db` on a Render Starter+ Persistent Disk; parent dirs auto-created) |
| `LC_PERSISTENT_DB` | Set to `on` when `LC_DB` points to durable mounted storage; defaults to `off` (Render free tier shows an honest `EPHEMERAL` warning banner and detects restarts) |
| `LC_ALLOW_DEMO_RESET` | Set to `on` to enable operator-only `POST /api/operator/demo-reset` (marks open synthetic permits `CANCELLED` while preserving all permit and audit rows); defaults to `off` |
| `LC_COOKIE_SECURE` | Set to `on`/`true` to force `Secure` cookies behind local TLS |
| `LC_SHOW_DEMO_PINS` | Set to `on` during the hackathon to display the synthetic demo credentials card on sign-in pages and protect seeded demo accounts from PIN change/deactivation; defaults to `off` (turn off after the hackathon). Uses single-source `DEMO_PIN_*` env vars (see `.env.example`). |
| `SARVAM_TIMEOUT_SECONDS` | Per-request timeout for Sarvam SDK calls; defaults to `15` |
| `MAX_AUDIO_BYTES` | Maximum accepted audio upload size; defaults to `1000000` |
| `RATE_LOGIN_PER_MIN` | Login rate limit; defaults to `10` |
| `RATE_VOICE_PER_MIN` | Voice endpoint rate limit; defaults to `20` |
| `RATE_REPORTS_PER_MIN` | CSV/PDF export rate limit; defaults to `30` |
| `RATE_DECIDE_PER_MIN` | Operator decision endpoint rate limit; defaults to `30` |
| `RATE_CLEAR_PER_MIN` | Crew confirmation endpoint rate limit; defaults to `30` |
| `RATE_API_PER_MIN` | General API rate limit; defaults to `240` |
| `LOG_FILE` | Optional server log destination |
| `TTS_MODEL` | Override the default TTS model (`bulbul:v4-flash`) |
| `TTS_SPEAKER` | Override the default Telugu TTS speaker (`kavitha_te_conversation`) |
| `TTS_HI_SPEAKER` | Override the default Hindi TTS speaker (`aparna_hi_customer`) |
| `TTS_EN_SPEAKER` | Override the default English (`en-IN`) TTS speaker (`simran_en_customer`) |
| `EXTRACTION` | Set to `off` to disable 105B extraction and use deterministic rules only |
| `LC_OPERATOR_AI_SUMMARY_ENABLED` | Set to `on` to enable operator-only Sarvam-105B AI summary; defaults to `off` |
| `RATE_OPERATOR_AI_SUMMARY_PER_MIN` | Operator AI summary requests per minute per session token; defaults to `3` |
| `LC_MAYURA_ENABLED` | Set to `on` to enable operator-only Mayura translation; defaults to `off` |
| `RATE_TRANSLATE_PER_MIN` | Mayura translation requests per minute per client address; defaults to `10` |
| `LC_DOCUMENT_AI_ENABLED` | Set to `on` to enable operator-only Sarvam Document AI cross-check; defaults to `off` |
| `RATE_DOCUMENT_PER_MIN` | Document AI cross-check requests per minute per client address; defaults to `10` |
| `MAX_DOCUMENT_BYTES` | Maximum uploaded synthetic document size in bytes; defaults to `5000000` (5 MB) |
| `MAX_DOCUMENT_PAGES` | Maximum PDF pages accepted for Document AI; defaults to `5` |
| `DOCUMENT_AI_MIN_CONFIDENCE` | Minimum confidence threshold (`0`–`1`) for required fields; defaults to `0.6` |
| `DOCUMENT_AI_POLL_TIMEOUT_SECONDS` | Bounded polling timeout in seconds for Document AI jobs; defaults to `45` |
| `LC_PRISM_ENABLED` | Set to `on` to enable Sarvam Prism (`POST /v2/systemone`) advisory ambiguity/negation check; defaults to `off` in code (enabled by owner on Render for demo) |
| `PRISM_THRESHOLD` | Probability cutoff (`0.5`–`0.99`) for blocking ambiguous/negation utterances; defaults to `0.7` |
| `PRISM_TIMEOUT_SECONDS` | Per-request timeout for Prism Decisions API calls (`2`–`30` s); defaults to `8` |
| `RATE_PRISM_PER_MIN` | Prism check rate limit per session token; defaults to `20` |
| `LC_DICTATE_ENABLED` | Set to `on` to enable operator-only Sarvam Dictate (`POST /v2/dictate`) shift-log voice notes; defaults to `off` in code (live-verified on Render 28 Dec 2026) |
| `RATE_DICTATE_PER_MIN` | Dictate transcription requests per minute per client IP/session token; defaults to `10` |
| `MAX_DICTATE_BYTES` | Maximum uploaded/recorded Dictate audio clip size in bytes; defaults to `2000000` (2 MB; Sarvam API supports up to 10 MB / 30 s) |
| `DICTATE_TIMEOUT_SECONDS` | Per-request timeout for Sarvam Dictate clip calls (`5`–`45` s); defaults to `20` |
| `DICTATE_MODEL` | Optional dated Dictate snapshot override (e.g. `dictate-v1-2026-11-05`); leave unset for default |

Do not assume an unset optional variable has a particular value; inspect the application defaults before changing deployment configuration.

## 8. Create demo accounts and run the app

### Create or reset synthetic demo PINs

With the virtual environment active:

```powershell
python manage.py
```

The script creates fresh six-digit PINs for Demo Lineman, Demo Operator and the three demo crew accounts. **PINs are printed once in the terminal and stored as salted hashes.** Record them securely for the local demo. Running this script again resets those demo PINs.

Do not use real employee names, real utility credentials or production PINs.

### Start the development server

```powershell
uvicorn app:app --reload
```

Open:

- Field / lineman / crew interface: http://127.0.0.1:8000/
- Operator dashboard: http://127.0.0.1:8000/operator

Use separate browser tabs or profiles to demonstrate the lineman, operator and individual crew accounts. The current server-side session lifetime is **15 minutes**.

Stop the development server with `Ctrl+C`.

## 9. Automated tests

Install development dependencies if not already installed:

```powershell
pip install -r requirements-dev.txt
```

Run the complete suite:

```powershell
python -m pytest -v
```

A Windows run (Python 3.13.5, `.venv`) on **29 December 2026** completed with **`807 passed, 0 failed, 0 skipped, 1 warning`** (including `test_personality.py` multilingual help/usage intent, `test_vad.py` for adaptive client-side mic auto-stop VAD, `test_dictate_and_fixes.py`, and `test_checkpoint4_fixes.py` for Sarvam Dictate, `teesukovacha` policy questions, stale banner clearing, persistence/restart recovery, return-waiting wording, Skip audio, and safety-before-YES replies; the single warning is a pre-existing `StarletteDeprecationWarning` for `httpx`/`httpx2`). This is a recorded run, not a guarantee for every machine or later revision. Always rerun the suite after changing code.

Useful focused commands:

```powershell
# Run all tests with a concise summary
python -m pytest -q

# Run one test module
python -m pytest -v test_rules.py

# Run tests matching a name
python -m pytest -v -k "crew or feeder"

# Compile-check Python modules
python -m compileall -q .
```

Most automated provider tests use deterministic mocks. A passing mocked test suite does not prove live provider behavior, microphone performance or field reliability.

## 10. Live Sarvam checks

### Live 105B extraction check (via Token Factory)

`check_sarvam.py` runs six synthetic request cases against the real Sarvam-105B model served through Token Factory Chat Completions V2 (`POST /v2/chat/completions`):

```powershell
python check_sarvam.py
```

It requires `SARVAM_API_KEY`, consumes API credits and prints structured results. It creates an in-memory state object only; it does **not** open or modify the SQLite permit database.

The owner reported **6/6 live cases passed** on 25 December 2026:
- valid request accepted
- unknown feeder blocked
- missing pole blocked
- ambiguous feeder blocked
- conflicting feeder blocked
- return wording blocked as a new request

### Live STT and TTS checks

The project owner has manually tested both Telugu and Hindi voice support and confirmed that they work:
- Saaras v4 speech-to-text is configured for Telugu (`te-IN`), Hindi (`hi-IN`), and English (`en-IN`) in code-mixed mode.
- Bulbul v4 Flash text-to-speech supports Telugu (`kavitha_te_conversation`), Hindi (`aparna_hi_customer`), and English (`en-IN`, default `simran_en_customer`).
- **Live verification status by language:** Telugu (`te-IN`) and Hindi (`hi-IN`) voice interactions have been live-tested by the project owner. English (`en-IN`) is selectable end-to-end and **live-verified on Render** (28 December 2026 demo video capture using synthesized `en-IN` voice input — `"Can I start work now?"`, `"LC return."`, `"Ramesh, clear?"`, `"Ramesh clear."`, `"Suresh clear."`, `"Mahesh clear."` — through live `saaras:v4` STT and `bulbul:v4-flash` `simran_en_customer` TTS; human-mic accent/noise testing still pending).
- All three languages retain the exact same read-back, mismatch handling, operator approval, read-only status-query answers, and individual crew-confirmation gates. Switching language mid-workflow changes reply language only, never permit state.

### Live Mayura translation check

Mayura v1 is integrated as an operator-only, advisory translation feature in the operator dashboard. The implementation supports source-language auto-detection and the configured Sarvam language set: Bengali (`bn-IN`), English (`en-IN`), Gujarati (`gu-IN`), Hindi (`hi-IN`), Kannada (`kn-IN`), Malayalam (`ml-IN`), Marathi (`mr-IN`), Odia (`od-IN`), Punjabi (`pa-IN`), Tamil (`ta-IN`) and Telugu (`te-IN`). Translation options include formal, modern-colloquial, classic-colloquial and code-mixed styles, with output-script and numeral-format controls.

The project owner has manually tested Mayura translation live and confirmed that it works. The feature remains disabled by default and must be deliberately enabled with `LC_MAYURA_ENABLED=on` in the intended demo environment. It is advisory only: translated text does not update permit fields or change workflow state. Translation requests are operator-authenticated, rate-limited and bounded by the configured input limit; the audit event records completion without storing the source or translated text.

### Live Document AI cross-check

Sarvam Document AI (`sarvam-vision-v1`, via `client.doc_ai.extract` / `get_status` / `get_results` in `mode="basic"`) is integrated as an operator-only, advisory synthetic permit-form cross-check (`LC_DOCUMENT_AI_ENABLED=off` by default). Live verification with generated English synthetic 1-page PDFs completed on 26 December 2026:
- The matching sample returned `MATCH` with 92%–98% confidence on extracted fields (`crew_names` returned `confidence=None`).
- The mismatched sample submitted through the operator browser UI returned `BLOCKED` in about 7 seconds, left permit state unchanged, and recorded audit metadata with `content=not_stored`.

Scanned photos, handwriting, multi-page PDFs, and Telugu/Hindi/code-mixed documents have not yet been live-tested. See [Sarvam integration notes](docs/SARVAM.md#document-ai-operator-only-advisory-cross-check) for accepted types, size/page limits, normalization rules, and official links.

### Operator AI summary live checks

Operator AI summary (`sarvam-105b`, `LC_OPERATOR_AI_SUMMARY_ENABLED=off` by default) was exercised live on 26–27 December 2026 against isolated synthetic snapshots (Scenarios A–D: `MISMATCH`+`ACTIVE`, `ACTIVE` only, `RETURNING` with 2 missing crew confirmations, and `RETURNED` with no mismatch) and through the operator browser UI with combined `MISMATCH`, `ACTIVE`, and `RETURNING` permits. Output separated recorded observations, pending workflow items, and human-review items without changing permit or audit records.

### Live Sarvam Prism check (Decisions API)

Sarvam Prism (`sarvam-prism`, `POST /v2/systemone`, `prism_check.py`) is flag-gated with `LC_PRISM_ENABLED=off` by default in code and enabled by the owner on Render for the demo. It is strictly advisory and can only block — never approve, confirm read-back, return, or advance a permit; deterministic rules remain authoritative, and audit logs record only verdict and coarse probability bands (`content=not_stored`). Owner live verification on 27 December 2026 (`LC_PRISM_ENABLED=on` locally and on Render) covered 4 synthetic voice cases:
- Clear Telugu (`"Feeder 2 pole 5 ki LC kavali"`): completed read-back, approval, and return.
- Telugu negation (`"Feeder 2 pole 5 ki LC vaddu"`): blocked (`IDLE`, `"Negation / Cancelled — No permit created"`).
- Ambiguous (`"LC kavali"`): blocked (`IDLE`, `"Missing or Ambiguous Feeder/Pole"`).
- Hindi negation (`"Feeder 2 pole 5 ke liye LC nahi chahiye"`): blocked (`IDLE`, negation/cancelled message in Hindi).

These checks establish behaviour only for those 4 synthetic voice cases, not universal accuracy across accents, speakers, noise, or arbitrary paraphrases.

These live checks establish successful testing for the tested inputs and environment, not universal accuracy across accents, speakers, microphones, noise conditions, language pairs, scanned/handwritten forms, or all model outputs. Automated provider tests use mocks and should not be described as live provider verification. Repeat live checks after changing SDK versions, models, prompts, configuration or audio handling.

## 11. API overview

Browser sessions use an `HttpOnly; SameSite=Strict` `lc_session` cookie (`Secure` on HTTPS) with an `X-CSRF-Token` double-submit header on state-changing requests. API clients and automated tests may authenticate with `Authorization: Bearer <session-token>`.

| Method | Route | Access | Purpose |
| --- | --- | --- | --- |
| POST | `/login` | Public (same-origin) | Authenticate demo name and PIN |
| GET | `/api/session` | Authenticated | Return active role, remaining time and CSRF token |
| POST | `/logout` | Authenticated | End current session and clear cookies |
| GET | `/status` | Authenticated | Read current workflow status |
| GET | `/crew-status` | Crew | Read only the signed-in crew member's own status |
| POST | `/voice` | Lineman / Crew | Submit WAV speech for the role's permitted workflow |
| POST | `/clear` | Crew | Confirm only the signed-in crew member |
| GET | `/dashboard` | Operator | Read latest permit, crew and audit snapshot |
| POST | `/decide/approve` | Operator | Explicitly approve a pending request |
| POST | `/decide/reject` | Operator | Reject a pending request |
| GET | `/api/notifications` | Authenticated | List private notifications for signed-in user |
| POST | `/api/notifications/{id}/read` | Authenticated | Mark caller's notification as read |
| GET | `/api/operator/users` | Operator | List synthetic accounts and status (no PINs/hashes) |
| POST | `/api/operator/users/{id}/pin` | Operator | Reset account PIN and invalidate sessions |
| POST | `/api/operator/users/{id}/deactivate` | Operator | Deactivate account with active-permit/last-operator guards |
| GET | `/api/operator/crew-candidates` | Operator | List crew accounts eligible for assignment |
| GET / PUT | `/api/operator/permit-crew` | Operator | Read or update crew roster before approval |
| GET | `/api/operator/permits` | Operator | Read permit history |
| GET | `/api/operator/permits/{id}/timeline` | Operator | Read chronological permit timeline without raw transcripts |
| GET | `/api/operator/feeders` | Operator | Read feeder workflow overview |
| GET | `/api/operator/audit` | Operator | Read filtered audit projection |
| GET | `/api/operator/reports/summary` | Operator | Read synthetic summary totals |
| GET | `/api/operator/reports/analytics` | Operator | Read date-bounded daily and feeder analytics |
| GET | `/api/operator/reports/operator-activity` | Operator | Read operator audit event counts |
| GET | `/api/operator/reports/permits.csv` | Operator | Export permit history CSV (formula-neutralized) |
| GET | `/api/operator/reports/audit.csv` | Operator | Export audit CSV (formula-neutralized) |
| GET | `/api/operator/reports/permits.pdf` | Operator | Export permit history PDF |
| GET | `/api/operator/reports/audit.pdf` | Operator | Export audit PDF |
| GET | `/api/operator/translation/config` | Operator | Read Mayura translation configuration |
| POST | `/api/operator/translate` | Operator | Advisory manual text translation (`LC_MAYURA_ENABLED`) |
| GET | `/api/operator/ai-summary/config` | Operator | Read Operator AI summary configuration |
| POST | `/api/operator/ai-summary` | Operator | Generate advisory workflow summary (`LC_OPERATOR_AI_SUMMARY_ENABLED`) |
| GET | `/api/operator/document-ai/config` | Operator | Read Document AI configuration and limits |
| GET | `/api/operator/document-ai/sample/{kind}` | Operator | Download synthetic matching or mismatched sample PDF |
| POST | `/api/operator/document-check` | Operator | Advisory cross-check of uploaded synthetic LC form vs latest permit |
| GET | `/api/operator/dictate/config` | Operator | Read Sarvam Dictate configuration, limits and domain vocabulary |
| POST | `/api/operator/dictate` | Operator | Advisory in-memory clip dictation (`LC_DICTATE_ENABLED`; live-verified on Render 28 Dec 2026) |
| GET | `/api/operator/dictate/notes` | Operator | List append-only saved operator shift notes |
| POST | `/api/operator/dictate/notes` | Operator | Append an edited shift note (audit records category only, `content=not_stored`) |
| GET | `/api/operator/storage` | Operator | Safe persistence metadata and `LC_ALLOW_DEMO_RESET` flag status (no file paths) |
| POST | `/api/operator/demo-reset` | Operator | Flag-gated reset closing open synthetic permits as `CANCELLED` (preserves all rows & audit) |

See [API details](docs/API.md) and [Phase 11 Authorization Matrix](docs/PHASE_11_AUTHORIZATION_MATRIX.md) for response behavior, limits and error codes.

## 12. Security and safety design

Implemented controls include:

- PINs stored as salted scrypt hashes.
- Five failed PIN attempts trigger a five-minute account lockout.
- Session tokens expire after 15 minutes; only token hashes are stored.
- Server-side role checks protect state-changing actions.
- The authenticated account, not a spoken name or request-body identity, determines who is acting.
- Audit writes are part of the state-change transaction; an audit failure rolls back the state change.
- AI extraction can block a request but cannot advance the state machine.
- Audio uploads are size-checked and WAV-validated; Document AI uploads enforce PDF/PNG/JPEG magic-byte checks, size/page caps, and reject encrypted or active-content PDFs.
- Browser security controls include `HttpOnly; SameSite=Strict` cookies (`Secure` on HTTPS), double-submit `X-CSRF-Token`, `Origin`/`Sec-Fetch-Site` cross-site checks, CSP/security headers, masked PIN reset modal, CSV formula neutralization, and escaped PDF generation.
- Rate limits and provider error sanitization are applied.

Known limitations include no HTTPS in the local development setup, in-memory rate limits, one active/latest permit at a time, one demo lineman account, `'unsafe-inline'` retained in CSP for inline scripts/styles, and no proof of physical crew presence or actual electrical clearance. Do not expose the local development server directly to the public internet.

**Never interpret `ACTIVE`, `RETURNED`, a feeder-board label, a crew acknowledgment or any dashboard state as permission to energize equipment.** Follow the utility's approved permit, isolation, testing, earthing, communication and restoration procedures independently.

## 13. Current project status and next work

### Completed / demonstrated

- Core deterministic permit workflow and SQLite persistence (`rules.py`, `store.py`).
- PIN authentication, role authorization, session-expiry countdown/discard UX, and append-only audit trail.
- Telugu, Hindi and English voice request, read-back and operator approval flow; Hindi voice support manually live-tested and owner-confirmed.
- Voice waveform/visual feedback (`#audio-visual`, `#waveform`) during listening, processing/elapsed feedback, and microphone lockout during TTS playback (`test_voice_visual.py`).
- Adaptive client-side mic auto-stop / Voice Activity Detection (`static/vad.js`, `/vad.js`, `test_vad.py`): tap mic once → live waveform + pulsing **`Listening…`** indicator + **`Auto-stops when you finish speaking`** hint + elapsed `Xs / 15s` timer → auto-stops and sends after `1.5s` silence following speech. Includes adaptive noise-floor calibration (substation hum won't hold the mic open; pauses `< 1.5s` mid-sentence won't cut off; single-frame click spikes rejected), `0.8s` minimum recording guard, `15s` hard auto-send cap, `5s` gentle no-speech retry prompt (Telugu/Hindi/English, zero `/voice` call, zero state change), manual tap-to-stop, **`Cancel recording`** discard button, and unchanged **Skip audio** TTS control. Pure client-side UX — deterministic backend rules remain the sole authority on LC state.
- Dedicated centered login screen and premium mobile-first responsive Operator and Lineman/Crew dashboards (`static/index.html`, `static/operator.html`, `static/auth.js`, `test_phase10e_ui.py`), with a fixed desktop operator viewport and contained tab scrolling.
- Complete Operator Console: Overview, Permit history (with per-permit timelines), Feeder board, Audit log (search, action and date filters), Reports (summary, analytics, operator activity, CSV and PDF exports), Account management (masked PIN reset modal, deactivation safeguards and pre-approval crew assignment), Mayura translation, AI summary, Document AI, and Dictate notes (flag-gated, live-verified on Render 28 Dec 2026).
- Per-user notification persistence, unread badge, mobile bottom-sheet / desktop dropdown UI, and mark-as-read API (`/api/notifications`).
- Mayura v1 operator-only advisory translation, manually live-tested and owner-confirmed; disabled by default (`LC_MAYURA_ENABLED=off`).
- Sarvam-105B (via Token Factory Chat Completions V2, `POST /v2/chat/completions`) Operator AI summary with strict JSON schema and deterministic workflow-state classification (`MISMATCH` in human review, `RETURNING` missing confirmations in pending items, false zero-confirmation claims removed); disabled by default (`LC_OPERATOR_AI_SUMMARY_ENABLED=off`). Live synthetic checks passed on 26–27 December 2026.
- Sarvam Document AI (`sarvam-vision-v1`) operator-only advisory cross-check (`document_ai.py`, `test_document_ai.py`), with synthetic matching/mismatched sample PDFs, `MATCH`/`BLOCKED` verdicts, advisory-only state safety, and `content=not_stored` auditing; disabled by default (`LC_DOCUMENT_AI_ENABLED=off`). Live verification with generated English synthetic 1-page PDFs completed on 26 December 2026 (`MATCH` at 92%–98% confidence; mismatched sample via UI `BLOCKED` in about 7 s, state unchanged). Scanned photos, handwriting, multi-page PDFs, and Telugu/Hindi/code-mixed documents have not yet been live-tested.
- Individual crew self-confirmation and return workflow.
- Phase 11 security and reliability hardening (`test_phase11_security.py`, `docs/PHASE_11_*.md`): `HttpOnly; SameSite=Strict` cookies, `X-CSRF-Token` double-submit CSRF, security headers, CSV formula neutralization, PDF escaping, timeouts, and Bandit/Gitleaks reviews.
- Automated Windows test run (Python 3.13.5, 29 December 2026): **`807 passed, 0 failed, 0 skipped, 1 warning`** (covers multilingual help/usage intent, adaptive VAD mic auto-stop, Checkpoint 4 swap feedback fixes, Sarvam Dictate mocked suite, `teesukovacha` / take-LC permission answers, stale banner clearing, status queries, Prism, Document AI, Mayura, security, and UI contracts).
- Checkpoint 4 swap feedback fixes (`test_checkpoint4_fixes.py`): startup never wipes permits/audit and tracks `app_meta.first_initialized_at` + `boot_count`; honest `EPHEMERAL` / `RESET` recovery banners detect cloud restarts/redeploys so `ACTIVE`/`RETURNING` permits never vanish silently; flag-gated `POST /api/operator/demo-reset` (`LC_ALLOW_DEMO_RESET=off`) preserves all rows and audit; return-initiated replies in Telugu/Hindi/English clearly announce waiting for crew confirmations with `0/3 → 1/3 → 2/3` counts and pending names; visible **Skip audio** button stops TTS playback without changing permit state; and `ACTIVE` *"Can I start work?"* replies place testing, earthing, and official utility procedure strictly before *"yes"*.
- Sarvam Dictate (`POST /v2/dictate`, `dictate_notes.py`, `test_dictate_and_fixes.py`) — 8th active Sarvam product, operator-only advisory shift-log voice notes (`LC_DICTATE_ENABLED=off` default in code; **live-verified on Render 28 December 2026**): in-memory audio validation (never persisted), substation domain vocabulary (feeders, crew, LC, earthing, testing, isolation), editable draft with Save/Discard, append-only `operator_notes` SQLite table with update/delete triggers, audit category only (`content=not_stored`), mobile **More** drawer entry, and zero permit-state mutations. Owner live run saved `"Checked Mango feeder 2 and pole number 5, earthing and testing completed"`, recorded `dictate_transcribed` + `dictate_note_saved`, and left permit state unchanged.
- Stranger-test voice personality (`personality.py`, `test_personality.py`), informed by first-time usability feedback from **a substation colleague** (27 December 2026): uses **existing models only** (Saaras v4, Sarvam-105B, Bulbul v4 Flash + reviewed deterministic Telugu/Hindi/English templates — zero LLM-generated safety wording, never changes LC state). Includes full/repeat-short identity responses, warm greeting, 6 varied non-repeating LC-only polite refusals with escalation (1–2 full, 3–4 shorter, 5+ firm) and reset on LC action or identity ask, electrical how-to safety redirect, calm abuse/bypass refusal, encouraging read-back / congratulations on approval / well-done on `RETURNED` (with tasteful mute-controlled Web Audio applause & reduced-motion confetti), and varied sorry-with-reason replies for every blocked outcome. Non-LC chatter stores only safe `personality_*` categories (`transcript=None`, `content=not_stored`).
- Positive-only crew-clear allowlist and Telugu/Hindi script return phrases (`test_crew_clear_negation.py`), ensuring negated or questioned confirmations never count as cleared and Devanagari punctuation (`।`/`॥`) negations fail closed across all states.
- Sarvam Prism (`sarvam-prism` via Token Factory Decisions API `POST /v2/systemone`, `prism_check.py`, `test_prism_check.py`) advisory ambiguity/negation second-check; `LC_PRISM_ENABLED=off` by default in code and enabled by owner on Render for demo. Can only block (never approve/confirm/return); deterministic rules remain authoritative; audit logs verdict and coarse probability bands (`content=not_stored`). Live-verified by the project owner on 27 December 2026 on 4 synthetic voice cases (clear Telugu issued/returned; Telugu negation, ambiguous `"LC kavali"`, and Hindi negation blocked with accurate reasons, state `IDLE`).
- Read-only status-query & return-policy answers (`classify_status_query` in `rules.py`, `personality.status_answer` / `return_policy_answer` / `new_request_policy_answer` / `feeder_status_answer`, `test_status_queries.py`, `test_new_request_policy.py`, `test_compact_banners_and_feeder_query.py`, `test_dictate_and_fixes.py`): Telugu, Hindi, English, and Saaras code-mix questions (including `"LCI return అయిందా?"`, `"నేను ఇప్పుడు work చేసుకోవచ్చా? LC request approve అయిందా?"`, `"work నడుస్తున్నప్పుడు LC return చేయొచ్చా?"`, `"ఇప్పుడు నేను కొత్త LC request పెట్టొచ్చా?"`, `"Ippudu nenu LC teesukovacha?"`, `"Feeder 2 meeda LC teesukovacha?"`, `"ఇప్పుడు feeder 2 status ఏంటి?"`, and `"line charge unda?"`) answer from authoritative permit/synthetic-feeder data without mutating state or counting as small-talk refusals; `"can I work"` answers YES **only** in `ACTIVE` and NO in every other state; `"line charge"` questions explicitly state that workflow records do not prove actual line charge; unknown feeder numbers apologize and list available synthetic feeders; pending crew names are shown to lineman/operator only (never leaked to crew accounts); crew confirmation questions and negations still fail closed. English (`en-IN`) is selectable alongside Telugu and Hindi in `#voice-language` (persisted per user in `localStorage`, default speaker `simran_en_customer`; live-verified on Render via synthesized voice input on 28 December 2026).
- Compact UI message hierarchy (`static/index.html`, `static/operator.html`): one slim expandable top summary bar (`<= ~60` chars, state chip, chevron, `aria-expanded`, auto-collapse after TTS or `8s`, persistent for `ACTIVE`/`RETURNING`, dismissible for `RETURNED`/`IDLE`/terminal) + one unified slim blocked/status bar (zero reply duplication) + one Heard/Reply detail card below the mic + private per-user **Alerts** history. Starting a new voice turn automatically clears stale blocked bars and prior terminal `MISMATCH`/`REJECTED`/`CANCELLED` banners so only the latest reason is visible.
- Limited live Sarvam 105B, STT, TTS, Mayura, AI summary, synthetic Document AI, Sarvam Prism, and Sarvam Dictate acceptance checks.

### Remaining / future work

1. Broader cross-device, multi-accent, and background-noise live acceptance testing for Saaras v4 STT, Bulbul v4 Flash TTS, Sarvam-105B extraction, Mayura translation, and Sarvam Dictate (incl. Telugu/Hindi shift notes).
2. Live Document AI verification on scanned photos, handwritten forms, multi-page PDFs, and Telugu/Hindi/code-mixed documents.
3. Multi-permit concurrent workflow handling beyond the single active/latest permit model.
4. Security follow-ups documented in [Phase 11 Implementation Status](docs/PHASE_11_IMPLEMENTATION_STATUS.md): nonce-based CSP refactor, transcript retention/redaction policy, TLS proxy header verification, and monitoring the unused transitive `pillow 13.0.0` advisory.
5. **Future roadmap only (not currently integrated):** Exploring Sarvam Voice Agents (Samvaad) for conversational multi-turn orchestration — kept strictly out of the current 8-product deterministic prototype.
6. Mobile-first web app — works in phone browser today; installable PWA/APK packaging is roadmap, no install needed for judging.

Historical Phase 4.4–9 notes are in [Phases 4.4–9 status](docs/PHASES_4_4_TO_9_STATUS.md).

## 14. Documentation

- [Product requirements](docs/PRD.md)
- [Architecture and state machine](docs/ARCHITECTURE.md)
- [API reference](docs/API.md)
- [Database design](docs/DATABASE.md)
- [Security and safety](docs/SECURITY.md)
- [Sarvam integration](docs/SARVAM.md)
- [Development guide](docs/DEVELOPMENT.md)
- [Testing guide](docs/TESTING.md)
- [Phase 4 operator dashboard](docs/PHASE4.md)
- [Phase 4.3 end-to-end workflow](docs/PHASE4_3.md)
- [Phase 4.4–9 integration status](docs/PHASES_4_4_TO_9_STATUS.md)
- [Phase 11 security audit](docs/PHASE_11_SECURITY_AUDIT.md)
- [Phase 11 authorization matrix](docs/PHASE_11_AUTHORIZATION_MATRIX.md)
- [Phase 11 security scan results](docs/PHASE_11_SECURITY_SCAN_RESULTS.md)
- [Phase 11 implementation status](docs/PHASE_11_IMPLEMENTATION_STATUS.md)

## 15. Hackathon demo walkthrough

Use only synthetic data.

1. Open the app ([live demo](https://lc-kavach-demo.onrender.com) or local server) — no URL typing is needed to switch between roles (see [Screenshots](#screenshots)). When `LC_SHOW_DEMO_PINS=on`, the **Field** and **Operator** sign-in pages display the current synthetic demo accounts and PINs directly in a compact **"Hackathon demo — synthetic data only"** card (turn `LC_SHOW_DEMO_PINS=off` after the hackathon). Tap **Use this demo account** next to **Demo Lineman**, then tap **Sign in**.
2. Say a request such as `Feeder number 2 pole 5 ki LC kavali`.
3. Read back the exact feeder and pole/section requested by the application.
4. Click **Switch role: Operator** in the header (or **Operator sign in →** on the Field sign-in page) to open the Operator Console (`OPERATOR ACCESS`; demo role switching still requires sign-in), tap **Use this demo account** next to **Demo Operator** on the demo credentials card (when enabled), tap **Sign in**, and explicitly approve the request.
5. Click **Switch role: Field** in the header (or **Lineman / Crew sign in →** on the Operator sign-in page) to return to the Field dashboard, sign in as **Demo Lineman**, and initiate the LC return workflow.
6. Sign in separately as each demo crew member on the Field sign-in page and submit their own confirmation.
7. Click **Switch role: Operator**, sign in as **Demo Operator**, and inspect the final workflow state and audit sequence. On mobile (`<= 768px`), use the bottom navigation bar (**Overview**, **Permits**, **Feeders**, **More**) — **More** opens the drawer for **Audit log**, **Reports**, **Account management**, **Mayura translation**, **AI summary**, **Document AI**, and **Dictate notes**.
8. *(Optional, when `LC_DOCUMENT_AI_ENABLED=on`)* Open **Document AI**, download the synthetic matching and mismatched sample PDFs, and run **Check document** to observe advisory `MATCH` and `BLOCKED` verdicts without changing permit state (see [Document AI screenshot](#operator-console--live-sarvam-document-ai-cross-check-desktop)).
9. *(Optional, when `LC_PRISM_ENABLED=on`)* Speak a Telugu negation (`"Feeder 2 pole 5 ki LC vaddu"`), Hindi negation (`"Feeder 2 pole 5 ke liye LC nahi chahiye"`), or ambiguous phrase (`"LC kavali"`) to observe fail-closed blocking (`IDLE`) with distinct reason messages and `prism_check` audit metadata (`content=not_stored`).
10. *(Optional, when `LC_DICTATE_ENABLED=on`; live-verified on Render 28 Dec 2026)* Open **Dictate notes** (under **More** on mobile), record or upload a short synthetic shift note (<= 30 s), review/edit the transcript, and click **Save note** (append-only; audio never stored; permit state unchanged) or **Discard draft**.

Try a wrong feeder, missing pole, ambiguous feeder, question, negation and unclear/silent input. Each must fail closed rather than guess or treat uncertainty as confirmation.

---

**Project status:** Public hackathon prototype with a synthetic-data-only live demo hosted on Render's free tier ([https://lc-kavach-demo.onrender.com](https://lc-kavach-demo.onrender.com)). There is **no production utility deployment**, no real utility data, no SCADA connection, and no real electrical control.

### Operator AI summary (advisory, disabled by default)

The operator console includes an optional Sarvam-105B summary of a bounded, read-only synthetic workflow snapshot. It summarizes permit state counts, feeder workflow counts and a small set of sanitized audit fields. Raw transcripts, credentials, PINs and raw event details are not sent. The feature is operator-authenticated and remains disabled unless `LC_OPERATOR_AI_SUMMARY_ENABLED=on` is configured alongside `SARVAM_API_KEY`.

AI output is advisory and may be incomplete or incorrect. It cannot approve, reject, return or clear a permit, and it must never be treated as an electrical safety assessment or authorization to switch, isolate, test, earth or energize equipment. Verify statements against the dashboard and audit records and follow the authorized utility procedure. Automated unit tests mock the provider; limited live Sarvam-105B checks passed on synthetic snapshots (Scenarios A–D and combined browser UI acceptance on 26–27 December 2026), which do not establish universal model accuracy.
