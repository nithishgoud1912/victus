import unittest

from victus_voice.controller import CaptureState


class CaptureStateTest(unittest.TestCase):
    def test_record_and_finish(self):
        state = CaptureState()
        key = state.begin("Command")
        self.assertEqual(state.mode, "Command")
        self.assertEqual(state.finish(), key)
        self.assertTrue(state.complete(key))
        self.assertEqual(state.phase, "ready")

    def test_cancel_invalidates_late_result(self):
        state = CaptureState()
        old = state.begin("Dictate")
        state.finish()
        state.cancel()
        new = state.begin("Command")
        self.assertNotEqual(old, new)
        state.finish()
        self.assertFalse(state.complete(old))
        self.assertTrue(state.complete(new))

    def test_wrong_event_and_repeated_key_are_rejected(self):
        state = CaptureState()
        with self.assertRaises(ValueError):
            state.finish()
        with self.assertRaises(ValueError):
            state.begin("Unknown")
        state.begin("Dictate")
        with self.assertRaises(ValueError):
            state.begin("Dictate")
