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
