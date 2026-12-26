# LC Kavach

**A multilingual voice-assisted Line Clear (LC) permit workflow prototype, with Telugu, Hindi, English and code-mixed interaction.**

## Hackathon demo — start here

- **Live demo:** [https://lc-kavach-demo.onrender.com](https://lc-kavach-demo.onrender.com)
- **Demo video:** [Watch the LC Kavach Sarvam voice demo on YouTube](https://youtu.be/Hg6E7qJm-pw?si=V2sBla6sBfc3jxxP)

**Cold-start note:** The live demo is hosted on Render's free instance. After a period of inactivity, the service may spin down. The first visit may take about one minute while the instance wakes up. If the page does not load immediately, wait and refresh.

**Demo access:** Demo PINs are shared privately with judges and are intentionally not published in this repository.

**Sarvam models integrated:** Saaras v4 (speech-to-text for Telugu and Hindi), Bulbul v4 Flash (Telugu and Hindi text-to-speech), Sarvam 105B (structured request extraction), and Mayura v1 (operator-only advisory translation; feature flag disabled by default). Hindi voice and Mayura translation have both been manually tested live by the project owner and confirmed working.

> **Safety notice:** LC Kavach is a hackathon/research prototype using synthetic feeder, pole and crew data. It is not an electrical safety system and must not replace approved utility procedures. It does not connect to SCADA or utility infrastructure and cannot switch, isolate, test, earth, energize or certify any equipment as safe.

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
2. The application transcribes the audio and checks the request with deterministic parsing and, when enabled, Sarvam 105B structured extraction.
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
| Speech-to-text | Sarvam Saaras v4, code-mixed mode, Telugu or Hindi locale |
| Structured request extraction | Sarvam 105B through Chat Completions V2 |
| Operator text translation | Sarvam Mayura v1, advisory-only and disabled by default |
| Operator document cross-check | Sarvam Document AI (`sarvam-vision-v1`), advisory-only and disabled by default |
| Text-to-speech | Sarvam Bulbul v4 Flash (Telugu and Hindi voices) |
| Browser UI | HTML, CSS and JavaScript under `static/` |
| Tests | pytest, FastAPI TestClient and mocked provider tests |

### Sarvam configuration

The current defaults documented and exercised by the project are:

- **Speech-to-text:** `saaras:v4`, `mode=codemix`, with `language_code=te-IN` or `hi-IN` selected for Telugu or Hindi input.
- **Text-to-speech:** `bulbul:v4-flash`, with `language_code=te-IN` or `hi-IN`. The documented Telugu speaker default is `kavitha_te_conversation`; the Hindi speaker default is `aparna_hi_customer`.
- **Structured extraction:** `sarvam-105b` through `POST /v2/chat/completions`.
- **Translation:** `mayura:v1` through the Sarvam text-translation API, exposed in the authenticated operator dashboard as an advisory translation tool.
- **Document AI cross-check:** `sarvam-vision-v1` through `client.doc_ai.extract` (`/doc-ai/v1/`), exposed in the operator dashboard **Document AI** tab as an advisory-only cross-check against the active/pending synthetic permit (`LC_DOCUMENT_AI_ENABLED=off` by default).

The Sarvam API key is read server-side from `SARVAM_API_KEY`. Never put it in browser code, commit it, paste it into an issue, or share it in screenshots. Live provider calls use API credits.

See [Sarvam integration notes](docs/SARVAM.md) for request settings and known limitations.

## 4. Repository layout

```text
lc-kavach/
├── app.py                 # FastAPI routes, voice pipeline and API responses
├── auth.py                # PIN authentication, sessions and role checks
├── rules.py               # Deterministic parsing and permit state machine
├── extraction.py          # Sarvam 105B structured extraction and validation
├── translation.py         # Mayura advisory translation wrapper
├── document_ai.py         # Sarvam Document AI (sarvam-vision-v1) advisory cross-check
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
LC_MAYURA_ENABLED=off
RATE_TRANSLATE_PER_MIN=10
```

Set the real value only in your ignored local `.env` file.

Optional settings documented by the application include:

| Variable | Purpose |
| --- | --- |
| `LC_DB` | SQLite database path; defaults to `lc_kavach.db` |
| `MAX_AUDIO_BYTES` | Maximum accepted audio upload size |
| `RATE_LOGIN_PER_MIN` | Login rate limit |
| `RATE_VOICE_PER_MIN` | Voice endpoint rate limit |
| `RATE_API_PER_MIN` | General API rate limit |
| `LOG_FILE` | Optional server log destination |
| `TTS_MODEL` | Override the default TTS model |
| `TTS_SPEAKER` | Override the default Telugu TTS speaker |
| `TTS_HI_SPEAKER` | Override the default Hindi TTS speaker (`aparna_hi_customer`) |
| `EXTRACTION` | Set to `off` to disable 105B extraction and use deterministic rules only |
| `LC_MAYURA_ENABLED` | Set to `on` to enable operator-only Mayura translation; defaults to `off` |
| `RATE_TRANSLATE_PER_MIN` | Mayura translation requests per minute per client address; defaults to `10` |
| `LC_DOCUMENT_AI_ENABLED` | Set to `on` to enable operator-only Sarvam Document AI cross-check; defaults to `off` |
| `RATE_DOCUMENT_PER_MIN` | Document AI cross-check requests per minute per client address; defaults to `10` |
| `MAX_DOCUMENT_BYTES` | Maximum uploaded synthetic document size in bytes; defaults to `5000000` (5 MB) |
| `MAX_DOCUMENT_PAGES` | Maximum PDF pages accepted for Document AI; defaults to `5` |
| `DOCUMENT_AI_MIN_CONFIDENCE` | Minimum confidence threshold (`0`–`1`) for required fields; defaults to `0.6` |
| `DOCUMENT_AI_POLL_TIMEOUT_SECONDS` | Bounded polling timeout in seconds for Document AI jobs; defaults to `45` |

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

A Windows run reported by the project owner on 25 December 2026 completed with **98 passed**. This is a recorded run, not a guarantee for every machine or later revision. Always rerun the suite after changing code.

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

### Live 105B extraction check

`check_sarvam.py` runs six synthetic request cases against the real Sarvam 105B endpoint:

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
- Saaras v4 speech-to-text is configured for Telugu (`te-IN`) and Hindi (`hi-IN`) in code-mixed mode.
- Bulbul v4 Flash text-to-speech supports Telugu and Hindi, using the configured locale and speaker for each language.
- Hindi voice interaction has been tested live by the project owner, including the application's voice response.
- The Hindi request flow retains the same read-back, mismatch handling, operator approval and individual crew-confirmation gates as the other supported voice paths.

### Live Mayura translation check

Mayura v1 is integrated as an operator-only, advisory translation feature in the operator dashboard. The implementation supports source-language auto-detection and the configured Sarvam language set: Bengali (`bn-IN`), English (`en-IN`), Gujarati (`gu-IN`), Hindi (`hi-IN`), Kannada (`kn-IN`), Malayalam (`ml-IN`), Marathi (`mr-IN`), Odia (`od-IN`), Punjabi (`pa-IN`), Tamil (`ta-IN`) and Telugu (`te-IN`). Translation options include formal, modern-colloquial, classic-colloquial and code-mixed styles, with output-script and numeral-format controls.

The project owner has manually tested Mayura translation live and confirmed that it works. The feature remains disabled by default and must be deliberately enabled with `LC_MAYURA_ENABLED=on` in the intended demo environment. It is advisory only: translated text does not update permit fields or change workflow state. Translation requests are operator-authenticated, rate-limited and bounded by the configured input limit; the audit event records completion without storing the source or translated text.

These owner-confirmed live checks establish successful testing for the tested phrases and environment, not universal accuracy across accents, speakers, microphones, noise conditions, language pairs or all translation styles. Automated provider tests use mocks and should not be described as live provider verification. Repeat live checks after changing SDK versions, models, prompts, configuration or audio handling.

## 11. API overview

Authenticated routes use:

`Authorization: Bearer <session-token>`

| Method | Route | Access | Purpose |
| --- | --- | --- | --- |
| POST | `/login` | Public | Authenticate demo name and PIN |
| POST | `/logout` | Authenticated | End current session |
| GET | `/status` | Authenticated | Read current workflow status |
| POST | `/voice` | Lineman / Crew | Submit WAV speech for the role's permitted workflow |
| POST | `/clear` | Crew | Confirm only the signed-in crew member |
| POST | `/decide/approve` | Operator | Explicitly approve a pending request |
| POST | `/decide/reject` | Operator | Reject a pending request |
| GET | `/api/operator/permits` | Operator | Read permit history |
| GET | `/api/operator/feeders` | Operator | Read feeder workflow overview |
| GET | `/api/operator/audit` | Operator | Read filtered audit projection |
| GET | `/api/operator/reports/summary` | Operator | Read synthetic summary totals |
| GET | `/api/operator/reports/permits.csv` | Operator | Export permit history CSV |
| GET | `/api/operator/reports/audit.csv` | Operator | Export audit CSV |
| GET | `/api/operator/document-ai/config` | Operator | Read Document AI configuration and limits |
| GET | `/api/operator/document-ai/sample/{kind}` | Operator | Download synthetic matching or mismatched sample PDF |
| POST | `/api/operator/document-check` | Operator | Advisory cross-check of uploaded synthetic LC form vs latest permit |

See [API details](docs/API.md) for response behavior, limits and error codes.

## 12. Security and safety design

Implemented controls include:

- PINs stored as salted scrypt hashes.
- Five failed PIN attempts trigger a five-minute account lockout.
- Session tokens expire after 15 minutes; only token hashes are stored.
- Server-side role checks protect state-changing actions.
- The authenticated account, not a spoken name or request-body identity, determines who is acting.
- Audit writes are part of the state-change transaction; an audit failure rolls back the state change.
- AI extraction can block a request but cannot advance the state machine.
- Audio uploads are size-checked and WAV-validated.
- Rate limits and provider error sanitization are applied.

Known limitations include no HTTPS in the local development setup, in-memory rate limits, one current permit, one demo lineman account, and no proof of physical crew presence or actual electrical clearance. Do not expose this development server to the public internet.

**Never interpret `ACTIVE`, `RETURNED`, a feeder-board label, a crew acknowledgment or any dashboard state as permission to energize equipment.** Follow the utility's approved permit, isolation, testing, earthing, communication and restoration procedures independently.

## 13. Current project status and next work

### Completed / demonstrated

- Core deterministic permit workflow and SQLite persistence.
- PIN authentication, role authorization and append-only audit trail.
- Telugu, Hindi and English voice request, read-back and operator approval flow; Hindi voice support manually live-tested and owner-confirmed.
- Mayura v1 operator-only advisory translation, manually live-tested and owner-confirmed; disabled by default.
- Individual crew self-confirmation and return workflow.
- Operator read-only permit history, feeder overview, audit projection, summary and CSV exports.
- Automated Windows test run: 98 passed.
- Limited live Sarvam 105B, STT and TTS acceptance checks.

### Remaining Phase 4.4–9 work

The later milestone is **in progress**, not complete. The tracked backlog is:

1. Session-expiry UX is implemented and owner-reported accepted: visible countdown/warning and active-recording discard on expiry/logout. The server-side 15-minute expiry remains unchanged.
2. Fully integrated operator UI for permit history, feeder board, filters, audit search and export links.
3. Notification persistence, per-user delivery/read state and notification UI.
4. Operator-managed user/crew account administration and crew assignment workflows, with audit coverage.
5. PDF reports and validated report layouts.
6. Expanded analytics and multi-permit edge-case coverage.
7. Additional cross-device and broader language/accent acceptance testing for Sarvam speech, extraction, TTS and Mayura. The project owner has already confirmed live Hindi voice and Mayura translation checks; broader coverage remains outstanding.

The current implementation status and acceptance notes are in [Phases 4.4–9 status](docs/PHASES_4_4_TO_9_STATUS.md). Do not mark an item complete without implementation and corresponding tests.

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

## 15. Hackathon demo walkthrough

Use only synthetic data.

1. Start the app and sign in as Demo Lineman.
2. Say a request such as `Feeder number 2 pole 5 ki LC kavali`.
3. Read back the exact feeder and pole/section requested by the application.
4. Sign in as Demo Operator in a separate tab and explicitly approve the request.
5. Return to the lineman tab and initiate the LC return workflow.
6. Sign in separately as each demo crew member and submit their own confirmation.
7. Return to the operator dashboard and inspect the final workflow state and audit sequence.

Try a wrong feeder, missing pole, ambiguous feeder, question, negation and unclear/silent input. Each must fail closed rather than guess or treat uncertainty as confirmation.

---

**Project status:** Local-first hackathon prototype. Public source repository; no production deployment, utility integration, SCADA connection or real electrical control.

### Operator AI summary (advisory, disabled by default)

The operator console includes an optional Sarvam-105B summary of a bounded, read-only synthetic workflow snapshot. It summarizes permit state counts, feeder workflow counts and a small set of sanitized audit fields. Raw transcripts, credentials, PINs and raw event details are not sent. The feature is operator-authenticated and remains disabled unless `LC_OPERATOR_AI_SUMMARY_ENABLED=on` is configured alongside `SARVAM_API_KEY`.

AI output is advisory and may be incomplete or incorrect. It cannot approve, reject, return or clear a permit, and it must never be treated as an electrical safety assessment or authorization to switch, isolate, test, earth or energize equipment. Verify statements against the dashboard and audit records and follow the authorized utility procedure. Tests mock the provider; they do not establish live model accuracy.
