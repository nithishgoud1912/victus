# Victus Voice

A clean, small Windows voice app inspired by the Infina workflow. Speak into a local microphone, review editable text, and copy it anywhere. Or switch to Command, review one supported action, and confirm it. This is independent of the original Victus server and does not require an account or API key.

## Start on Windows 11

Install 64-bit Python 3.12 from python.org with Tcl/Tk and the Python launcher. In PowerShell from this project:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[voice]"
.\.venv\Scripts\python.exe -m victus_voice --setup-model
.\.venv\Scripts\python.exe -m victus_voice
```

The first install and English model download use the network. Dictation is local after setup. The default model and notes are under `%LOCALAPPDATA%\VictusVoice`. If you cannot download the model, you can still open the app and type into the editor. A model already downloaded in faster-whisper format can be selected with `--model-dir PATH`.

## Use

- **Dictate:** hold the button to record; release to transcribe. Or use F6 in the app to start and finish. Escape discards the pending capture. Text appends to the editable draft. Copy explicitly, then paste it yourself into Claude, an editor, or any other app.
- **Command:** select Command, dictate or type `save note the meeting starts at ten`, `open Notepad`, or `open Calculator`. Choose **Review command…** and check what it will do. Nothing runs until you explicitly choose Yes. Clear draft to start fresh.
- This release does not send messages, press Enter into other apps, start listening on boot, or offer wake words or arbitrary OS commands. It uses an English model. No audio is stored by the app. Do not copy secrets into an OS clipboard with history or sync enabled.

## Troubleshooting

- If capture fails, enable microphone access for desktop apps in Windows Settings, then check the default input device and try again. Use typed input in the meantime.
- If transcription says the model is missing, run `--setup-model` or supply the directory containing the model and tokenizer. The app never fetches a model while listening.
- If the app cannot find Tk, reinstall standard Python from python.org with Tcl/Tk enabled. If the Windows Notepad or Calculator binary is unavailable, the app reports failure.
- An interrupted clipboard write or launch failure does not run a fallback action. The note folder must allow normal writes and atomic file publication (such as local NTFS). Notes exist only after confirmation.

## Verify

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[voice]"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe -m victus_voice --smoke-test
```

The smoke test opens and closes the real desktop UI and uses synthetic responses instead of listening to the microphone. It exercises copy, command isolation, rejection and confirmed local note writes. The offline speech diagnostic accepts a 16 kHz, mono, 16-bit PCM WAV of up to 30 seconds via `--transcribe-wav PATH`. Neither replaces a manual hardware microphone test.
