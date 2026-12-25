# Security and safety

## In place
- Salted scrypt PIN hashes; 5 failures lock an account for 5 minutes
- 15-minute tokens, only their hash stored, kept per browser tab
- Role checked on the server inside the transaction that makes the change
- Identity comes from the token, never from the request body or the voice
- Logins, actions and refusals logged with user ID; successful status reads are not
- A failed audit write rolls back the change
- Code, not an AI model, decides state changes; the model can only block
- Upload size limit, WAV validation, per-address rate limits
- Provider errors are generic to users; detail goes to the server log with the key redacted

## Known gaps
- No HTTPS yet: PINs and tokens are only safe on localhost
- A login proves who knows the PIN, not who is physically clear
- Whoever runs manage.py sees all PINs
- Rate limits are in memory, per address and per process; users behind one proxy share them
- Server log access depends on who can reach the machine or LOG_FILE
- Others can lock an account by guessing wrong
- One lineman account and one permit at a time
- Transcripts are sent to Sarvam 105B for the request check

## Data
Synthetic accounts only. Audio goes to Sarvam and is not saved by the app; transcripts are stored.
