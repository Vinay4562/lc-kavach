# Sarvam usage

| Use | Model | Settings |
| --- | --- | --- |
| Speech to text | saaras:v4 | mode codemix, language `te-IN`, `hi-IN`, or `en-IN` |
| Text to speech | bulbul:v4-flash | `kavitha_te_conversation` (`te-IN`), `aparna_hi_customer` (`hi-IN`), `simran_en_customer` (`en-IN`) |

- The key is read from `SARVAM_API_KEY`, server side only.
- `TTS_MODEL` and `TTS_SPEAKER` override the voice.
- The browser stops recording at 28 s (REST limit 30 s).
- Planned: keyterms for feeder and crew names.

## Sarvam-105B via Token Factory

**Inference platform:** [Sarvam Token Factory](https://docs.sarvam.ai/api/token-factory) provides India-hosted GPU inference for `sarvam-105b` using the same `SARVAM_API_KEY` and credit balance as Sarvam's other APIs. LC Kavach uses **only** Chat Completions V2 (`POST /v2/chat/completions`, SDK `client.chat.completions_v2`). It does **not** use the Responses API, Embeddings API, or other open-weight models on Token Factory.

**Extraction call (`extraction.py`):** `POST /v2/chat/completions` (SDK `chat.completions_v2`), model `sarvam-105b`, temperature 0, `reasoning_effort` null, 500 max tokens, 8 s timeout, `max_retries=0`.

**Operator summary call (`operator_summary.py`):** `POST /v2/chat/completions` (SDK `chat.completions_v2`), model `sarvam-105b`, temperature 0, `reasoning_effort` null, 900 max tokens, 12 s timeout, `max_retries=0`, strict JSON schema. Disabled by default (`LC_OPERATOR_AI_SUMMARY_ENABLED=off`).

**Structured extraction:** strict JSON schema with intent, feeder, section, work description, crew names, missing fields and ambiguous fields. Anything not matching is rejected.

**Block rules:** wrong intent, missing, ambiguous or unknown values, unlisted crew, or disagreement with the deterministic parser. The model cannot create, approve or change a permit.

**Mocked tests:** cover request shape, rejection and blocking. They do not show that the real model extracts correctly.

**Live results (December 25, 2026):** one request with `reasoning_effort` "none" and the earlier prompt. It succeeded and matched the structure, but returned "section_identifier" as the feeder. The check blocked it.

**Live run, `reasoning_effort` null (user's machine):** 5 of 6 passed. "LC return chestunnam" was classed as a request by the model and accepted. `rules.py` now blocks return wording, and the prompt was clarified. The clarified prompt is not yet verified live.

**Limitations**
- Return wording is a fixed word list; other ways of saying it can slip through to read-back and approval
- Model output can vary between runs; one passing run is not proof
- A new request fails while the model is unavailable (unless `EXTRACTION=off`)
- With `EXTRACTION=off`, only the word list and parser check what was said
- Not used for read-back, approval, return or crew confirmation
- Tested feeders are made up; noise and different speakers are untested


## Mayura translation (operator-only, advisory)

- Model: `mayura:v1`, using the official Python SDK call `client.text.translate(...)` and the `POST /translate` API.
- Feature flag: `LC_MAYURA_ENABLED=off` by default. Set to `on` only after a Sarvam key is configured server-side.
- Authentication: operator role required for both configuration and translation endpoints.
- Input cap: 1,000 characters. Supported source values are `auto` and Mayura's 11 documented language codes; target must be one of those 11 codes.
- Supported modes: `formal`, `modern-colloquial`, `classic-colloquial`, `code-mixed`. Script and numeral choices are validated against the documented options.
- Provider timeout: 12 seconds per request; automatic retries disabled to avoid repeated billable requests.
- Rate limit: `RATE_TRANSLATE_PER_MIN`, default 10 requests per minute per client address/process.
- Audit: successful use records only `mayura_translation_completed`, provider name and `content=not_stored`. Source and translated text are not written to the audit log.
- The endpoint does not read or write permit fields or invoke the state machine. Translation is display-only and must be independently checked. It cannot approve, reject, return, confirm clearance or establish electrical safety.
- Automated tests mock the provider. A live test requires the operator to enable the feature and use an authorized Sarvam key; no live provider call is claimed by this test suite.

Official references: [Mayura model](https://docs.sarvam.ai/api/api-guides-tutorials/models/mayura), [Text translation API](https://docs.sarvam.ai/api/api-guides-tutorials/text-processing/translation), [SDK timeouts and retries](https://docs.sarvam.ai/api/getting-started/sdks).


## Hindi voice support (field workflow)

- Saaras v4 accepts Hindi using `language_code=hi-IN`; the field UI sends the selected language with the WAV upload.
- Bulbul v4 Flash generates Hindi using `language_code=hi-IN`; the default Hindi speaker is `aparna_hi_customer`, configurable with `TTS_HI_SPEAKER`.
- Telugu remains the default and retains `kavitha_te_conversation` (configurable with `TTS_SPEAKER`).
- Deterministic rules recognize Hindi feeder/pole number phrases, negation, return wording, cancellation and crew-clear wording. The 105B extraction instructions accept Hindi, Telugu, English and code-mixed input; extraction remains advisory and can only block a request.
- Hindi and Telugu use the same exact read-back, authenticated operator approval and individually authenticated crew confirmation gates. Language selection never changes permissions or permit-state rules.
- English (`en-IN`): selectable in the field UI (`#voice-language`), persisted per user in `localStorage`, wired through `saaras:v4` (`language_code="en-IN"`, `mode="codemix"`), `bulbul:v4-flash` (`language_code="en-IN"`, default speaker `simran_en_customer`, configurable with `TTS_EN_SPEAKER`), `extraction.py`, `rules.py`, and `personality.py` (including read-only status-query and return-policy answers). **Status:** live-verified on Render via synthesized voice input during the 28 December 2026 demo video capture (`"Can I start work now?"`, `"LC return."`, `"Ramesh, clear?"`, `"Ramesh clear."`, `"Suresh clear."`, `"Mahesh clear."`); human-microphone accent/noise testing still pending.
- Telugu and Hindi voice have been owner live-tested; automated tests use mocked provider responses and do not establish transcription or synthesis accuracy across accents or noise.
- Official documentation: [Saaras language codes](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/how-to/specify-language-codes), [Bulbul language selection](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/how-to/set-the-language), [Bulbul voice guidance](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/best-practices).

## Operator AI summary

`operator_summary.py` uses the V2 chat completions SDK with `sarvam-105b` and strict JSON-schema output. The operator-only endpoint is disabled by default (`LC_OPERATOR_AI_SUMMARY_ENABLED=off`). When explicitly enabled, it sends a bounded synthetic snapshot containing permit counts/states, feeder workflow counts and up to ten sanitized audit events. It excludes transcripts, credentials, PINs and raw event detail. Provider calls use a bounded timeout and no retries. Deterministic classification post-processing keeps `MISMATCH` / `RECORDED_MISMATCH_STATE` permits in `human_review_items` (never in `pending_items`), keeps missing crew return confirmations exclusively in `pending_items` for `RETURNING` permits (using the exact supplied `return_confirmations_missing` count), and prevents zero clear-confirmation counts on non-`RETURNING` permits from being reported as missing confirmations. All existing grounding checks remain enforced and invalid or incomplete output fails closed. The result is display-only and never changes permit state or establishes field safety.

## Document AI (operator-only, advisory cross-check)

- **Model / API:** `sarvam-vision-v1` via the current `doc_ai` REST API (`POST /doc-ai/v1/job/extract`, `GET /doc-ai/v1/job/{job_id}/status`, `GET /doc-ai/v1/job/{job_id}/results`) and Python SDK (`client.doc_ai.extract`, `get_status`, `get_results`). The `model` argument is left omitted in `client.doc_ai.extract(...)` because the installed `sarvamai 0.1.52` SDK notes that passing `"sarvam-vision"` returns `400 MODEL_INVALID`. The legacy `client.document_intelligence` API (`/doc-digitization/job/v1`) is deprecated and is not used.
- **Auth & key:** Server-side `SARVAM_API_KEY` sent via `api-subscription-key`. Never exposed to browsers.
- **Feature flag:** `LC_DOCUMENT_AI_ENABLED=off` by default. When off, `POST /api/operator/document-check` returns `503` before reading upload content or calling Sarvam.
- **Access & rate limit:** Operator role only for config, sample PDF downloads, and document check. Rate-limited with `RATE_DOCUMENT_PER_MIN` (default `10` requests/min).
- **Accepted uploads:** LC Kavach restricts uploads to **PDF, PNG, and JPEG** (`.pdf`, `.png`, `.jpg`, `.jpeg`) even though Sarvam Document AI also supports TIFF, DOCX, and flat ZIP — restricting formats avoids archive/macro/TIFF parser risk. Server enforces magic-byte validation, extension/MIME consistency, rejects dangerous multi-extension names, encrypted/active-content PDFs (`/Encrypt`, `/JavaScript`, `/JS`, `/Launch`, `/EmbeddedFile`, `/OpenAction`), corrupt/truncated files, and defaults to `MAX_DOCUMENT_BYTES=5000000` (5 MB) and `MAX_DOCUMENT_PAGES=5` (official API supports up to 100 MiB and 500 pages).
- **Data handling & privacy:** Files are processed strictly in memory and never persisted. Uploaded documents are sent to Sarvam with a canonical filename (`permit.pdf` / `permit.png` / `permit.jpg`). Audit records log only `document_ai_check_completed` with `provider=sarvam-vision-v1`, `verdict`, allowlisted field names (`matched`/`mismatched`/`missing`), and `content=not_stored`. Document content, extracted values, filenames, PINs, and session tokens are never logged or audited.
- **Timeout, polling & retries:** `max_retries=0` on every provider call (no automatic retries on billable calls), HTTP timeout from `SARVAM_TIMEOUT_SECONDS` (default 15 s), bounded job polling via `DOCUMENT_AI_POLL_TIMEOUT_SECONDS` (default 45 s, max 40 polls). Sanitized error codes distinguish `DISABLED`, `NOT_CONFIGURED`, `QUOTA_EXHAUSTED` (HTTP 402), `TIMEOUT`, `JOB_REJECTED`, `INVALID_RESPONSE`, and `PROVIDER_ERROR`.
- **Pricing / credits:** Official docs list `mode="basic"` at ₹1.00/page and `mode="advanced"` at ₹2.50/page (`₹100` free credits on signup). LC Kavach uses `mode="basic"`.
- **Extraction fields & deterministic comparison (`document_ai.py`):**
  - **Required for `MATCH`:** `feeder` and `section` (pole/section). Both must be present, unambiguous, meet `DOCUMENT_AI_MIN_CONFIDENCE` (default `0.6`, when confidence is returned), and match the latest recorded permit exactly.
  - **Advisory (displayed, never overwrite permit state):** `permit_date`, `crew_names`, `time_window`, `work_description`.
  - **Normalization rules:** Safe whitespace/control-char cleanup; lowercasing; Devanagari (`०-९`) and Telugu (`౦-౯`) digit transliteration; stripping common English/Telugu/Hindi label prefixes (`feeder`/`fdr`/`ఫీడర్`/`फीडर`, `pole`/`section`/`పోల్`/`సెక్షన్`/`पोल`/`सेक्शन`); `YYYY-MM-DD`, `DD-MM-YYYY`, and `DD/MM/YYYY` ISO date parsing; strict matching against `rules.FEEDERS` and `rules.CREW` aliases. Any ambiguity or unknown value produces `MISMATCH` and blocks the cross-check verdict (`BLOCKED`).
  - **State safety:** Output is advisory-only (`advisory_only: true`, `electrical_safety_assessment: false`, `content_stored: false`). It never approves, rejects, returns, confirms, or modifies permit state.
- **Synthetic demo samples:** `GET /api/operator/document-ai/sample/matching` and `/mismatch` generate watermarked in-memory PDFs (`"SYNTHETIC DEMO — NOT A REAL PERMIT"`) using invented data or the latest synthetic permit fields.
- **Limitations:** Automated tests mock the SDK; mocked tests do not establish live extraction accuracy on scanned/handwritten/code-mixed forms. Live verification with generated English synthetic 1-page PDFs (`mode="basic"`, `sarvam-vision-v1`) completed cleanly on December 26, 2026 (matching sample -> `MATCH`, 92%–98% confidence; mismatched sample via operator browser UI -> `BLOCKED` in ~7 s, permit state unchanged, audit recorded `content=not_stored`). Scanned photos, handwriting, multi-page PDFs, and Telugu/Hindi/code-mixed documents have not yet been live-tested.

Official references: [Document AI overview](https://docs.sarvam.ai/api-reference-docs/doc-ai/overview), [Document AI Extract](https://docs.sarvam.ai/api-reference-docs/doc-ai/extract), [Document AI pricing](https://docs.sarvam.ai/api/api-guides-tutorials/getting-started/pricing), [SDK overview](https://docs.sarvam.ai/api/getting-started/sdks).

## Sarvam Prism (Decisions API — live-verified on 4 synthetic voice cases)

- **Status:** Implemented in `prism_check.py` and counted as the 7th active Sarvam product. `LC_PRISM_ENABLED=off` by default in code; enabled by the owner on Render for the demo.
- **Model / API:** `sarvam-prism` via Token Factory Decisions API (`POST /v2/systemone`, SDK `client.decisions.create`). Shares `SARVAM_API_KEY` and credits.
- **Owner live verification (27 December 2026, `LC_PRISM_ENABLED=on` locally and on Render, 4 synthetic voice cases):**
  - Clear Telugu (`"Feeder 2 pole 5 ki LC kavali"`): read-back, LC issued and returned.
  - Telugu negation (`"Feeder 2 pole 5 ki LC vaddu"`): blocked, `"Negation / Cancelled — No permit created"`, state `IDLE`.
  - Ambiguous (`"LC kavali"`): blocked, `"Missing or Ambiguous Feeder/Pole"`, state `IDLE`.
  - Hindi negation (`"Feeder 2 pole 5 ke liye LC nahi chahiye"`): blocked, negation/cancelled message in Hindi, state `IDLE`.
- **Observed direct SDK probe (27 December 2026, synthetic phrases, `PRISM_THRESHOLD=0.7`):**
  - `"Feeder number 2 pole 5 ki LC kavali"` → `ambiguous: 0.1196`, `negation_or_cancel: 0.1189` (`clear`).
  - `"Feeder 2 pole 5 ki LC vaddu"` → `ambiguous: 0.1107`, `negation_or_cancel: 0.6064` (5× higher than clear request; Romanized `vaddu` is also caught deterministically by `rules.py`).
  - `"LC kavali"` → `ambiguous: 0.4537`, `negation_or_cancel: 0.0719` (caught deterministically as missing feeder/pole).
  - `"Feeder 2 pole 5 ke liye LC nahi chahiye"` → `ambiguous: 0.0862`, `negation_or_cancel: 0.9043` (Romanized `nahi` is also caught deterministically by `rules.py`).
- **Typed `noul` (yes/no probability `0..1`) questions:**
  - `ambiguous`: detects ambiguity, conflicting feeder/pole values, hesitation, or unclear wording.
  - `negation_or_cancel`: detects negation, refusal, question, cancellation, or returning a permit instead of requesting a new LC.
- **Safety contract:** Can **only block** (`prism_blocked:ambiguous` / `prism_blocked:negation_or_cancel`); can never approve, confirm read-back, return, or advance state. Deterministic rules remain authoritative. Any error, timeout, invalid response, rate-limit skip, or disabled flag falls back to the exact existing deterministic + 105B path.
- **Blocked-reason messages:** Negations/cancellations return a localised negation message (`NEGATION_OR_CANCEL`, matching selected Telugu/Hindi language) instead of asking for feeder/pole again; missing/ambiguous feeder or pole keeps the ask-clearly message (`AMBIGUOUS_OR_MISSING`); mismatches keep mismatch (`WRONG_OR_CONFLICTING`); silence/unclear keeps unclear (`UNCLEAR_OR_SILENCE`).
- **Config & limits:** `LC_PRISM_ENABLED=off` default in code (enabled by owner on Render for demo), `PRISM_THRESHOLD=0.7` (`0.5`–`0.99`), `PRISM_TIMEOUT_SECONDS=8` (`2`–`30` s, `max_retries=0`), `RATE_PRISM_PER_MIN=20`. Official docs state 32,768 tokens/question, 60 s server timeout, ₹4.00 / 1M input tokens, ₹0.00 / 1M output tokens (`output_tokens=0`).
- **Audit & privacy:** Writes append-only `action='prism_check'` with fixed JSON (`{"provider":"sarvam-prism","verdict":"...","amb_band":"low|medium|high","neg_band":"low|medium|high","content":"not_stored"}`) — no raw transcript, no raw Prism payload, and no raw float displayed as safety proof.
- **Limitations:** Automated tests mock `client.decisions.create`. Live verification is scoped strictly to the 4 synthetic voice cases above; it does not prove universal accuracy across accents, speakers, noise, or arbitrary paraphrases. Per SDK documentation, `sarvam-prism` probabilities can vary slightly between identical requests (top answer is stable).

## Sarvam Dictate (8th active product — operator-only shift notes, live-verified 28 Dec 2026)

- **Status:** Implemented in `dictate_notes.py` and exposed in the operator console **Dictate notes** tab (plus mobile **More** drawer). Flag-gated with `LC_DICTATE_ENABLED=off` by default in code; **live-verified on Render on 28 December 2026** (automated tests also mock `client.dictate.transcribe`).
- **Owner live verification (28 December 2026, Render):** Operator **Dictate notes** transcribed and saved `"Checked Mango feeder 2 and pole number 5, earthing and testing completed"`, audit logged `dictate_transcribed` + `dictate_note_saved` (`content=not_stored`, `audio=not_stored`), and permit state remained unchanged. This verifies the tested synthetic shift-note flow; broader multi-accent/noise and Telugu/Hindi dictation checks remain future testing.
- **Model / API:** `POST https://api.sarvam.ai/v2/dictate` (clip endpoint for recordings <= 30 s) via the installed `sarvamai 0.1.52` SDK method `client.dictate.transcribe(...)`. Official docs list dated snapshots such as `dictate-v1-2026-11-05` and `dictate-v1-2026-11-04` (leave `DICTATE_MODEL` unset for default). Uses the same server-side `SARVAM_API_KEY` (`api-subscription-key` header).
- **Access, limits & privacy:** Operator-only across config, transcription, and append-only note routes. Enforces `RATE_DICTATE_PER_MIN` (default `10`/min), `MAX_DICTATE_BYTES` (default `2,000,000` B; official API allows up to 10 MB / 30 s), `DICTATE_TIMEOUT_SECONDS` (default `20` s, `max_retries=0`), and magic-byte validation for WAV, WebM, OGG, MP4/M4A, MP3, and FLAC. Audio bytes are processed strictly in memory and never persisted.
- **Domain vocabulary:** Built dynamically from `rules.FEEDERS` (`Lotus`, `Mango`, `Temple`), `rules.CREW` (`Ramesh`, `Suresh`, `Mahesh`), and substation terms (`LC`, `Line Clear`, `earthing`, `testing`, `isolation`, `feeder`, `pole`, `read-back`, `substation`, `permit`) with strictly unique `sounds_like` entries.
- **Safety & audit:** Returns raw `transcript` alongside cleaned `text` in an editable draft box with **Save note** (append-only `operator_notes` SQLite table with `BEFORE UPDATE`/`BEFORE DELETE` abort triggers) and **Discard draft**. Audit rows record only `dictate_transcribed` / `dictate_note_saved` categories and safe metadata (`content=not_stored`, `audio=not_stored`). Dictate never reads, approves, rejects, returns, confirms, or modifies any LC permit state.
- **Official references:** [Dictate overview](https://docs.sarvam.ai/api/dictate), [Dictate clip API reference](https://docs.sarvam.ai/api-reference/dictate/clip), [Model IDs](https://docs.sarvam.ai/api/getting-started/models).
