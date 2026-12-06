# Verification record (2026-12-06)

- All 26 unit tests passed on Windows with Python 3.12.10.
- Three consecutive Windows Tk desktop smoke runs passed. The actual GUI used injected fake speech and checked editing-path integration, clipboard copy, command isolation, declining confirmation, and confirmed local file creation.
- Separate Linux CPU/int8 validation installed the package and speech extras, downloaded the real English model and ran real Whisper on offline synthetic fixtures. The open-calculator and save-note speech clips passed through the corrected parser. These did not launch Windows apps.
- Testing caught and fixed STT-inserted punctuation in command mode, Windows console encoding in the smoke test, and restricted Windows folders that disallow hard-link creation.
- Not qualified: a spoken live microphone trial, background/ambient speech accuracy, real launching of the allowlisted Windows apps, multilingual speech, or a signed installer. No screen control or microphone recording is needed for the automated checks.
