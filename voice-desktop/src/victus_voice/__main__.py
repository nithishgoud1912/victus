"""Entry point and explicit offline-model setup commands."""
import argparse
import os
from pathlib import Path
import sys


def data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA")
    return (Path(base) if base else Path.home() / ".local" / "share") / "VictusVoice"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Victus Voice: local desktop dictation")
    parser.add_argument("--model-dir", type=Path, default=data_dir() / "models" / "base.en")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--setup-model", action="store_true", help="Download the English model once (network required)")
    modes.add_argument("--transcribe-wav", type=Path, metavar="WAV", help="Offline diagnostic: transcribe a 16 kHz mono PCM16 WAV")
    modes.add_argument("--smoke-test", action="store_true", help="Exercise the actual GUI with fake speech; then exit")
    args = parser.parse_args(argv)
    try:
        if args.setup_model:
            from huggingface_hub import snapshot_download
            args.model_dir.mkdir(parents=True, exist_ok=True)
            snapshot_download("Systran/faster-whisper-base.en", local_dir=args.model_dir,
                              allow_patterns=["config.json", "model.bin", "tokenizer.json", "vocabulary.*", "preprocessor_config.json"])
            for name in ("config.json", "model.bin", "tokenizer.json"):
                if not (args.model_dir / name).is_file():
                    raise RuntimeError(f"Model setup did not produce {name}.")
            print(f"English model ready: {args.model_dir}")
            return 0
        if args.transcribe_wav:
            import wave
            import numpy as np
            from .audio import LocalTranscriber
            with wave.open(str(args.transcribe_wav), "rb") as source:
                if (source.getnchannels(), source.getsampwidth(), source.getframerate()) != (1, 2, 16000):
                    raise ValueError("Use a mono, 16 kHz, 16-bit PCM WAV.")
                if not 0 < source.getnframes() <= 480000:
                    raise ValueError("Use a WAV between 0 and 30 seconds long.")
                frames = source.readframes(source.getnframes())
                if len(frames) != source.getnframes() * 2:
                    raise ValueError("WAV data is truncated.")
            text = LocalTranscriber(args.model_dir).transcribe(np.frombuffer(frames, "<i2").astype("float32") / 32768, "en")
            if not text.strip():
                raise ValueError("No speech detected.")
            print(text)
            return 0
        from .ui import run
        return run(args.model_dir, data_dir() / "notes", smoke=args.smoke_test)
    except Exception as exc:
        print(f"Victus Voice: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
