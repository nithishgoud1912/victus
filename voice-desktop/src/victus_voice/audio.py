"""Bounded in-memory microphone capture and local Whisper transcription."""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite
from pathlib import Path
from threading import Lock
from typing import Any

SAMPLE_RATE = 16_000
_MIN_INPUT_FRAMES = SAMPLE_RATE // 5
_SILENCE_RMS = 0.0001


class AudioError(RuntimeError):
    """An audio operation could not be completed."""


@dataclass
class _Capture:
    rate: int
    max_frames: int
    lock: Any = field(default_factory=Lock)
    chunks: list[Any] = field(default_factory=list)
    frame_count: int = 0
    discarded: bool = False
    stream: Any = None


class Recorder:
    """Record on request, retaining no more than max_seconds in RAM."""

    def __init__(self, max_seconds: float = 30) -> None:
        if not isfinite(max_seconds) or max_seconds < 1 / SAMPLE_RATE:
            raise ValueError("max_seconds must be finite and include at least one sample.")
        self._max_seconds = max_seconds
        self._capture: _Capture | None = None
        self._lifecycle_lock = Lock()

    def start(self) -> None:
        """Open the default input, trying its native rate if 16 kHz fails."""
        with self._lifecycle_lock:
            if self._capture is not None:
                raise AudioError("The microphone is already recording.")
            try:
                import sounddevice as sd
            except (ImportError, OSError) as exc:
                raise AudioError("Microphone support is unavailable. Install the voice dependencies.") from exc

            try:
                self._capture = self._open(sd, SAMPLE_RATE)
                return
            except Exception as initial:
                try:
                    default_rate = round(float(sd.query_devices(kind="input")["default_samplerate"]))
                    if default_rate <= 0 or default_rate == SAMPLE_RATE:
                        raise initial
                    self._capture = self._open(sd, default_rate)
                    return
                except Exception as fallback:
                    raise AudioError("Could not open the default microphone. Check its connection and permissions.") from fallback

    def _open(self, sd: Any, rate: int) -> _Capture:
        frame_limit = int(rate * self._max_seconds)
        if frame_limit < 1:
            raise ValueError("Recording limit is too short for the input sample rate.")
        capture = _Capture(rate, frame_limit)

        def receive(indata: Any, frames: int, time_info: Any, status: Any) -> None:
            del time_info, status
            with capture.lock:
                if capture.discarded:
                    raise sd.CallbackStop
                keep = min(frames, len(indata), capture.max_frames - capture.frame_count)
                if keep > 0:
                    # PortAudio reuses the incoming array as soon as we return.
                    capture.chunks.append(indata[:keep, 0].copy())
                    capture.frame_count += keep
                if capture.frame_count >= capture.max_frames:
                    raise sd.CallbackStop

        try:
            capture.stream = sd.InputStream(
                samplerate=rate, channels=1, dtype="float32", callback=receive
            )
            capture.stream.start()
        except Exception:
            if capture.stream is not None:
                self._dispose(capture.stream, discard=True)
            raise
        return capture

    @staticmethod
    def _dispose(stream: Any, *, discard: bool) -> Exception | None:
        """Close even when stopping or aborting fails."""
        error = None
        try:
            (stream.abort if discard else stream.stop)()
        except Exception as exc:
            error = exc
        finally:
            try:
                stream.close()
            except Exception as exc:
                if error is None:
                    error = exc
        return error

    def stop(self) -> Any:
        """Close the stream and return 16 kHz mono float32 samples."""
        with self._lifecycle_lock:
            capture, self._capture = self._capture, None
            if capture is None:
                raise AudioError("No recording is in progress.")
            # Never hold the callback lock while asking PortAudio to stop.
            error = self._dispose(capture.stream, discard=False)
            with capture.lock:
                capture.discarded = True
                chunks, capture.chunks = capture.chunks, []
            if error is not None:
                raise AudioError("Could not finish the recording. Try again.") from error
        if not chunks:
            raise AudioError("No microphone audio was captured. Try recording again.")
        try:
            import numpy as np
        except ImportError as exc:
            raise AudioError("Audio processing is unavailable. Install the voice dependencies.") from exc
        data = np.concatenate(chunks).astype(np.float32, copy=False)
        if capture.rate == SAMPLE_RATE:
            return data
        # A native-rate stream is always kept in memory and converted once.
        out_size = len(data) * SAMPLE_RATE // capture.rate
        if not out_size:
            raise AudioError("The recording is too short to convert. Try recording again.")
        target_points = np.arange(out_size, dtype=np.float64) * (capture.rate / SAMPLE_RATE)
        return np.interp(target_points, np.arange(len(data)), data).astype(np.float32)

    def cancel(self) -> None:
        """Drop the current audio, close the microphone, and allow a fresh start."""
        with self._lifecycle_lock:
            capture, self._capture = self._capture, None
            if capture is None:
                return
            with capture.lock:
                capture.discarded = True
                capture.chunks.clear()
            self._dispose(capture.stream, discard=True)


class LocalTranscriber:
    """Transcribe recordings with a user-provided on-disk faster-whisper model."""

    def __init__(self, model_dir: Path) -> None:
        self.model_dir = Path(model_dir).expanduser()
        self._model: Any = None
        self._model_lock = Lock()

    def _load_model(self) -> Any:
        # These checks prevent the tokenizer's optional remote fallback as well
        # as accidentally treating the path as the name of a repository.
        path = self.model_dir.resolve()
        missing = [name for name in ("model.bin", "tokenizer.json") if not (path / name).is_file()]
        if not path.is_dir() or missing:
            raise AudioError(
                "Local Whisper model not found or incomplete. Select a faster-whisper model folder "
                "containing model.bin and tokenizer.json."
            )
        try:
            from faster_whisper import WhisperModel
        except (ImportError, OSError) as exc:
            raise AudioError("Transcription is unavailable. Install the voice dependencies.") from exc
        return WhisperModel(str(path), device="cpu", compute_type="int8", local_files_only=True)

    def transcribe(self, samples: Any, language: str | None = "en") -> str:
        """Return blank for silence/recordings under 200 ms; None detects language."""
        try:
            import numpy as np

            audio = np.asarray(samples, dtype=np.float32)
            if audio.ndim != 1 or not np.all(np.isfinite(audio)):
                raise AudioError("Expected valid 16 kHz mono audio.")
            if audio.size < _MIN_INPUT_FRAMES:
                return ""
            if np.linalg.norm(audio.astype(np.float64)) / audio.size**0.5 < _SILENCE_RMS:
                return ""

            if language is not None:
                language = language.strip().lower() or None
            with self._model_lock:
                if self._model is None:
                    self._model = self._load_model()
                segments, _ = self._model.transcribe(audio, language=language)
                return " ".join(segment.text.strip() for segment in segments if segment.text.strip())
        except AudioError:
            raise
        except ImportError as exc:
            raise AudioError("Audio processing is unavailable. Install the voice dependencies.") from exc
        except Exception as exc:
            raise AudioError("Local transcription failed. Check the model folder and language.") from exc
