import unittest

from victus_voice.actions import parse_command


class VoiceCommandPunctuationTests(unittest.TestCase):
    def test_stt_punctuation_after_app_is_accepted(self):
        result = parse_command("Open calculator.")
        self.assertEqual((result.kind, result.value), ("open", "calculator"))

    def test_stt_punctuation_after_note_trigger_preserves_body(self):
        result = parse_command("Save note, bring the blue folder.")
        self.assertEqual((result.kind, result.value), ("note", "bring the blue folder."))
        self.assertEqual(parse_command("Save note: meeting at 2 p.m.").value, "meeting at 2 p.m.")

    def test_instructions_after_allowlisted_app_are_still_rejected(self):
        for text in ("Open calculator. Then send", "Open calculator --flag", "Open calculator;"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                parse_command(text)
