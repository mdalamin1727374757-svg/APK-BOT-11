# Testing report (Phase 1)
Automated: `python -m pytest -q` (dispatcher flow with fake Telegram/AI, failover, ban/flood, backup restore,
APK signature and icon).
Not tested: real Telegram, real Gemini/Groq/OpenAI keys, Render deployment, installing the APK on a phone.

## Not implemented
See REMAINING.md. Voice transcription was not tested against a real API.
