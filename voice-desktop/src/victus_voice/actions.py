"""Parse the deliberately small command grammar and implement its local actions."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal
from uuid import uuid4

MAX_NOTE_BYTES = 16 * 1024
_APP_EXECUTABLES = {"notepad": "notepad.exe", "calculator": "calc.exe"}
_OPEN_COMMAND = re.compile(r"open (notepad|calculator)[.!?]?", re.IGNORECASE | re.ASCII)
_NOTE_PREFIX = re.compile(r"save note(?:[:,])?[ 	]+", re.IGNORECASE | re.ASCII)


@dataclass(frozen=True, slots=True)
class Command:
    kind: Literal["note", "open"]
    value: str


def _validate_note(body: str) -> str:
    cleaned = body.strip()
    if not cleaned:
        raise ValueError("A note needs some text.")
    if "\x00" in cleaned:
        raise ValueError("Notes cannot contain NUL characters.")
    try:
        size = len(cleaned.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise ValueError("Note text is not valid UTF-8.") from exc
    if size > MAX_NOTE_BYTES:
        raise ValueError(f"A note cannot exceed {MAX_NOTE_BYTES} UTF-8 bytes.")
    return cleaned


def parse_command(text: str) -> Command:
    """Return a data-only command. The caller decides whether to execute it."""
    candidate = text.strip()
    app = _OPEN_COMMAND.fullmatch(candidate)
    if app:
        return Command("open", app.group(1).lower())

    prefix = _NOTE_PREFIX.match(candidate)
    if prefix:
        return Command("note", _validate_note(candidate[prefix.end() :]))
    if candidate.casefold() == "save note":
        raise ValueError("A note needs some text.")
    raise ValueError("Use 'save note <text>', 'open notepad', or 'open calculator'.")


def _system_directory() -> Path:
    # Use the Windows API, not PATH, CWD, registry aliases, or inherited variables.
    import ctypes

    capacity = 32768
    buffer = ctypes.create_unicode_buffer(capacity)
    length = ctypes.WinDLL("kernel32", use_last_error=True).GetSystemDirectoryW(
        buffer, capacity
    )
    if not 0 < length < capacity:
        raise OSError("Could not find the Windows system directory.")
    directory = Path(buffer.value)
    if not directory.is_absolute():
        raise OSError("Windows returned a non-absolute system directory.")
    return directory


def launch_app(name: str) -> None:
    """Launch one known Windows system app, without a shell or supplied arguments."""
    executable = _APP_EXECUTABLES.get(name)
    if executable is None:
        raise ValueError("That app is not in the launch allowlist.")
    if sys.platform != "win32":
        raise OSError("Launching apps is available only on Windows.")

    path = _system_directory() / executable
    if not path.is_file():
        raise FileNotFoundError(f"The Windows system app is not available: {name}.")
    subprocess.Popen([str(path)], shell=False, close_fds=True)


def _publish_note(source: Path, destination: Path) -> None:
    if sys.platform == "win32":
        # On Windows os.rename fails if the destination already exists.
        os.rename(source, destination)
    else:
        # POSIX rename can replace an existing file; a link cannot.
        os.link(source, destination)


def save_note(directory: Path, body: str) -> Path:
    """Publish a complete UTF-8 note to an unused filename in directory."""
    payload = (_validate_note(body) + "\n").encode("utf-8")
    directory.mkdir(parents=True, exist_ok=True)
    # A unique temporary file is fsynced before an atomic no-replace publish.
    temp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=directory, prefix=".victus-note-", suffix=".tmp", delete=False
        ) as temp:
            temp_path = Path(temp.name)
            temp.write(payload)
            temp.flush()
            os.fsync(temp.fileno())

        for _ in range(5):
            destination = directory / f"note-{uuid4().hex}.txt"
            try:
                _publish_note(temp_path, destination)
            except FileExistsError:
                continue
            return destination
        raise FileExistsError("Could not allocate a unique Victus note filename.")
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
