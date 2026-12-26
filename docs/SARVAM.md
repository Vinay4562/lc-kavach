# Sarvam usage

| Use | Model | Settings |
| --- | --- | --- |
| Speech to text | saaras:v4 | mode codemix, language te-IN |
| Text to speech | bulbul:v4-flash | voice kavitha_te_conversation, te-IN |

- The key is read from `SARVAM_API_KEY`, server side only.
- `TTS_MODEL` and `TTS_SPEAKER` override the voice.
- The browser stops recording at 28 s (REST limit 30 s).
- Planned: keyterms for feeder and crew names.

## Sarvam 105B
**Call:** `POST /v2/chat/completions` (SDK `chat.completions_v2`), model `sarvam-105b`, temperature 0, `reasoning_effort` null, 500 max tokens, 8 s timeout, no retries. V2 is documented as needing beta access.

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
- Hindi voice support must be validated with live audio on the user's device. Automated tests use mocked provider responses and do not establish transcription or synthesis accuracy.
- Official documentation: [Saaras language codes](https://docs.sarvam.ai/api/api-guides-tutorials/speech-to-text/how-to/specify-language-codes), [Bulbul language selection](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/how-to/set-the-language), [Bulbul voice guidance](https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/best-practices).

## Operator AI summary

`operator_summary.py` uses the V2 chat completions SDK with `sarvam-105b` and strict JSON-schema output. The operator-only endpoint is disabled by default (`LC_OPERATOR_AI_SUMMARY_ENABLED=off`). When explicitly enabled, it sends a bounded synthetic snapshot containing permit counts/states, feeder workflow counts and up to ten sanitized audit events. It excludes transcripts, credentials, PINs and raw event detail. Provider calls use a bounded timeout and no retries. Invalid or incomplete output fails closed. The result is display-only and never changes permit state or establishes field safety. Unit tests mock the provider; live model accuracy has not been verified by those tests.
