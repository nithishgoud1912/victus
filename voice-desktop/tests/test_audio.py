from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from victus_voice.audio import AudioError, LocalTranscriber, Recorder, SAMPLE_RATE

try:
    import numpy as np
except ImportError:
    np = None


class FakeSoundDevice:
    class CallbackStop(Exception):
        pass

    def __init__(self, *, native_only=False, start_error=False, stop_error=False):
        self.native_only = native_only
        self.start_error = start_error
        self.stop_error = stop_error
        self.attempted_rates = []
        self.streams = []

    def query_devices(self, *, kind):
        assert kind == "input"
        return {"default_samplerate": 48_000}

    def InputStream(self, *, samplerate, channels, dtype, callback):
        self.attempted_rates.append(samplerate)
        if self.native_only and samplerate != 48_000:
            raise ValueError("Unsupported sample rate")
        assert channels == 1 and dtype == "float32"
        stream = FakeStream(callback, start_error=self.start_error, stop_error=self.stop_error)
        self.streams.append(stream)
        return stream


class FakeStream:
    def __init__(self, callback, *, start_error, stop_error):
        self.callback = callback
        self.start_error = start_error
        self.stop_error = stop_error
        self.started = self.closed = self.aborted = self.stopped = False

    def start(self):
        self.started = True
        if self.start_error:
            raise RuntimeError("Test start failure")

    def stop(self):
        self.stopped = True
        if self.stop_error:
            raise RuntimeError("Test stop failure")

    def abort(self):
        self.aborted = True

    def close(self):
        self.closed = True

    def push(self, data):
        self.callback(data, len(data), None, None)


class RecorderLifecycleTests(unittest.TestCase):
    def test_cleans_up_stream_after_failed_start(self):
        backend = FakeSoundDevice(start_error=True)
        with patch.dict(sys.modules, {"sounddevice": backend}):
            recorder = Recorder()
            with self.assertRaisesRegex(AudioError, "default microphone"):
                recorder.start()
            self.assertTrue(backend.streams[0].aborted)
            self.assertTrue(backend.streams[0].closed)
            self.assertTrue(backend.streams[1].closed)
            recorder.cancel()

    def test_cancel_is_idempotent_and_allows_restart_without_stop(self):
        backend = FakeSoundDevice()
        with patch.dict(sys.modules, {"sounddevice": backend}):
            recorder = Recorder()
            self.assertFalse(backend.streams)
            recorder.start()
            with self.assertRaisesRegex(AudioError, "already recording"):
                recorder.start()
            recorder.cancel()
            recorder.cancel()
            self.assertTrue(backend.streams[0].closed)
            self.assertTrue(backend.streams[0].aborted)
            with self.assertRaisesRegex(AudioError, "No recording"):
                recorder.stop()
            recorder.start()
            self.assertEqual(len(backend.streams), 2)
            with self.assertRaisesRegex(AudioError, "No microphone audio"):
                recorder.stop()

    def test_stop_closes_even_if_stopping_fails(self):
        backend = FakeSoundDevice(stop_error=True)
        with patch.dict(sys.modules, {"sounddevice": backend}):
            recorder = Recorder()
            recorder.start()
            with self.assertRaisesRegex(AudioError, "Could not finish"):
                recorder.stop()
        self.assertTrue(backend.streams[0].closed)

    def test_rejects_nonfinite_or_nonpositive_duration(self):
        for duration in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                Recorder(duration)


@unittest.skipIf(np is None, "numpy is not installed")
class PcmTests(unittest.TestCase):
    def test_starts_only_on_request_and_copies_bounded_buffer(self):
        backend = FakeSoundDevice()
        with patch.dict(sys.modules, {"sounddevice": backend}):
            recorder = Recorder(max_seconds=0.001)
            self.assertFalse(backend.streams)
            recorder.start()
            source = np.arange(20, dtype=np.float32).reshape((-1, 1))
            with self.assertRaises(backend.CallbackStop):
                backend.streams[0].push(source)
            source[:] = 0
            samples = recorder.stop()
        np.testing.assert_array_equal(samples, np.arange(16, dtype=np.float32))
        self.assertEqual(samples.dtype, np.float32)

    def test_falls_back_to_default_rate_and_converts_to_16_khz(self):
        backend = FakeSoundDevice(native_only=True)
        with patch.dict(sys.modules, {"sounddevice": backend}):
            recorder = Recorder()
            recorder.start()
            backend.streams[0].push(np.arange(48, dtype=np.float32).reshape((-1, 1)))
            samples = recorder.stop()
        self.assertEqual(backend.attempted_rates, [SAMPLE_RATE, 48_000])
        np.testing.assert_array_equal(samples, np.arange(0, 48, 3, dtype=np.float32))

    def test_silence_does_not_need_a_model(self):
        missing = Path("missing-model")
        transcriber = LocalTranscriber(missing)
        self.assertEqual(transcriber.transcribe(np.zeros(SAMPLE_RATE)), "")
        self.assertEqual(transcriber.transcribe(np.ones(10)), "")
        with self.assertRaisesRegex(AudioError, "16 kHz mono"):
            transcriber.transcribe(np.ones((2, 2)))
        with self.assertRaisesRegex(AudioError, "model not found"):
            transcriber.transcribe(np.ones(SAMPLE_RATE))

    def test_loads_only_model_directory_and_preserves_language_selection(self):
        model_args, requests = [], []

        def fake_whisper(path, **kwargs):
            model_args.append((path, kwargs))

            def transcribe(samples, *, language):
                requests.append((samples.dtype, language))
                return iter(SimpleNamespace(text=text) for text in (" first ", " ", "second")), None

            return SimpleNamespace(transcribe=transcribe)

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            (path / "model.bin").touch()
            with patch.dict(sys.modules, {"faster_whisper": SimpleNamespace(WhisperModel=fake_whisper)}):
                transcriber = LocalTranscriber(path)
                with self.assertRaisesRegex(AudioError, "tokenizer.json"):
                    transcriber.transcribe(np.ones(SAMPLE_RATE))
                self.assertEqual(model_args, [])
                (path / "tokenizer.json").touch()
                self.assertEqual(transcriber.transcribe(np.ones(SAMPLE_RATE), " TE "), "first second")
                self.assertEqual(transcriber.transcribe(np.ones(SAMPLE_RATE), None), "first second")
        self.assertEqual(model_args, [(str(path.resolve()), {
            "device": "cpu", "compute_type": "int8", "local_files_only": True,
        })])
        self.assertEqual(requests, [(np.float32, "te"), (np.float32, None)])


if __name__ == "__main__":
    unittest.main()
