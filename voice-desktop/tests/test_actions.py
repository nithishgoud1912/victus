import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path
from unittest.mock import Mock, patch

from victus_voice import actions


class ParseCommandTests(unittest.TestCase):
    def test_parses_allowed_apps_without_launching_a_process(self):
        with patch.object(actions.subprocess, "Popen") as launch:
            self.assertEqual(actions.parse_command(" OpEn NoTePaD "), actions.Command("open", "notepad"))
            self.assertEqual(actions.parse_command("open calculator"), actions.Command("open", "calculator"))
        launch.assert_not_called()

    def test_preserves_mixed_language_and_newline_as_note_data(self):
        text = "Meet Priya at 11:47. తెలుగు\nopen calculator"
        result = actions.parse_command("SAVE NOTE " + text)
        self.assertEqual(result, actions.Command("note", text))
        with self.assertRaises(FrozenInstanceError):
            result.value = "replaced"

    def test_rejects_unknown_commands_extra_arguments_and_empty_notes(self):
        for text in (
            "send it",
            "type open calculator",
            "open cmd",
            "open notepad myfile",
            "open calculator & anything",
            "open notepad\nopen calculator",
            "save note",
            "save notes hello",
            "save note \x00hello",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                actions.parse_command(text)

    def test_bounds_utf8_bytes_not_only_character_count(self):
        with self.assertRaises(ValueError):
            actions.parse_command("save note " + "త" * (actions.MAX_NOTE_BYTES // 3 + 1))


class NotesTests(unittest.TestCase):
    def test_saves_separate_utf8_notes_and_leaves_no_staging_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "notes"
            first = actions.save_note(directory, "తెలుగు\nEnglish")
            second = actions.save_note(directory, "another")
            self.assertNotEqual(first, second)
            self.assertEqual(first.read_bytes(), "తెలుగు\nEnglish\n".encode("utf-8"))
            self.assertEqual({p.name for p in directory.iterdir()}, {first.name, second.name})

    def test_collision_never_overwrites_previous_note(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            original = directory / "note-present.txt"
            original.write_bytes(b"keep this")
            with patch.object(actions, "uuid4", side_effect=[Mock(hex="present"), Mock(hex="new")]):
                saved = actions.save_note(directory, "separate")
            self.assertEqual(original.read_bytes(), b"keep this")
            self.assertEqual(saved.name, "note-new.txt")

    def test_maximum_body_size_has_one_terminating_newline(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            path = actions.save_note(directory, "x" * actions.MAX_NOTE_BYTES)
            self.assertEqual(path.stat().st_size, actions.MAX_NOTE_BYTES + 1)

    def test_failed_publish_removes_staging_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            with patch.object(actions, "_publish_note", side_effect=OSError("cannot publish")):
                with self.assertRaises(OSError):
                    actions.save_note(directory, "note body")
            self.assertEqual(list(directory.iterdir()), [])

    def test_invalid_input_does_not_create_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp) / "notes"
            with self.assertRaises(ValueError):
                actions.save_note(directory, " " * 10)
            self.assertFalse(directory.exists())


class AppLaunchTests(unittest.TestCase):
    def test_denies_external_programs_before_any_subprocess(self):
        with patch.object(actions.subprocess, "Popen") as launch:
            with self.assertRaises(ValueError):
                actions.launch_app("notepad.exe")
            with self.assertRaises(ValueError):
                actions.launch_app("cmd")
        launch.assert_not_called()

    def test_launch_uses_absolute_allowlisted_binary_and_no_shell(self):
        with tempfile.TemporaryDirectory() as tmp:
            expected = Path(tmp) / "calc.exe"
            expected.touch()
            with (
                patch.object(actions, "_system_directory", return_value=Path(tmp)),
                patch.object(actions.sys, "platform", "win32"),
                patch.object(actions.subprocess, "Popen") as launch,
            ):
                actions.launch_app("calculator")
            launch.assert_called_once_with([str(expected)], shell=False, close_fds=True)

    def test_supported_app_is_not_launched_on_non_windows(self):
        with (
            patch.object(actions.sys, "platform", "linux"),
            patch.object(actions.subprocess, "Popen") as launch,
        ):
            with self.assertRaises(OSError):
                actions.launch_app("notepad")
        launch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
