"""Review-first desktop UX. No simulated input into other apps."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter import messagebox, ttk

from .actions import launch_app, parse_command, save_note
from .controller import CaptureState


class VoiceWindow:
    def __init__(self, root, recorder, transcriber, notes_dir: Path):
        self.root, self.recorder, self.transcriber, self.notes_dir = root, recorder, transcriber, notes_dir
        self.state = CaptureState()
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="victus-stt")
        self.future = None
        self.poll_id = None
        self.timer = None
        self.closed = False
        self.mode = tk.StringVar(value="Dictate")
        self.status = tk.StringVar(value="Ready. Hold to speak, or type below.")
        root.title("Victus Voice")
        root.minsize(525, 380)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.bind("<Escape>", lambda _: self.cancel())
        root.bind("<KeyRelease-F6>", lambda _: self.toggle())

        panel = ttk.Frame(root, padding=20)
        panel.grid(sticky="nsew")
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(4, weight=1)
        ttk.Label(panel, text="Victus Voice", font=("Segoe UI", 19, "bold")).grid(sticky="w")
        ttk.Label(panel, text="Local speech • Review before acting").grid(sticky="w", pady=(0, 10))
        controls = ttk.Frame(panel)
        controls.grid(sticky="ew", pady=(0, 8))
        self.lanes = []
        for label in ("Dictate", "Command"):
            radio = ttk.Radiobutton(controls, text=label, variable=self.mode, value=label)
            radio.pack(side="left", padx=(0, 12))
            self.lanes.append(radio)
        self.hold = ttk.Button(controls, text="Hold to speak")
        self.hold.pack(side="left", padx=5)
        self.hold.bind("<ButtonPress-1>", self.on_hold)
        self.hold.bind("<ButtonRelease-1>", self.on_release)
        self.hold.bind("<Leave>", lambda _: self.finish() if self.state.phase == "recording" and self.mouse_capture else None)
        self.toggle_button = ttk.Button(controls, text="Start / Finish (F6)", command=self.toggle)
        self.toggle_button.pack(side="left", padx=5)
        ttk.Button(controls, text="Cancel", command=self.cancel).pack(side="left")
        self.mouse_capture = False
        ttk.Label(panel, textvariable=self.status, wraplength=620).grid(sticky="w", pady=(0, 7))
        self.editor = tk.Text(panel, height=9, wrap="word", undo=True)
        self.editor.grid(sticky="nsew")
        bottom = ttk.Frame(panel)
        bottom.grid(sticky="ew", pady=(10, 0))
        self.copy_button = ttk.Button(bottom, text="Copy text", command=self.copy)
        self.copy_button.pack(side="left")
        self.apply_button = ttk.Button(bottom, text="Review command…", command=self.review)
        self.apply_button.pack(side="left", padx=8)
        ttk.Button(bottom, text="Clear draft", command=self.clear_draft).pack(side="left", padx=8)
        ttk.Label(panel, text="Commands: save note [text] · open Notepad · open Calculator", wraplength=620).grid(sticky="w", pady=(8, 0))

    def on_hold(self, _):
        if self.state.phase == "ready":
            self.mouse_capture = True
            self.start()
        return "break"

    def on_release(self, _):
        if self.mouse_capture and self.state.phase == "recording":
            self.finish()
        return "break"

    def toggle(self):
        if self.state.phase == "recording":
            self.finish()
        elif self.state.phase == "ready":
            self.mouse_capture = False
            self.start()

    def _buttons(self):
        busy = self.state.phase != "ready"
        for control in (*self.lanes, self.copy_button, self.apply_button):
            control.state(["disabled"] if busy else ["!disabled"])

    def start(self):
        if self.future is not None and not self.future.done():
            self.status.set("The previous transcription is still stopping. Try again shortly.")
            return
        try:
            self.state.begin(self.mode.get())
            self.recorder.start()
        except Exception as exc:
            self.state.cancel()
            self.recorder.cancel()
            self.status.set(f"Could not start microphone: {exc}")
            self._buttons()
            return
        self.status.set("Recording. Release the button or press F6 to finish; Esc discards.")
        self.timer = self.root.after(30000, self.finish)
        self._buttons()

    def _stop_timer(self):
        if self.timer is not None:
            self.root.after_cancel(self.timer)
            self.timer = None

    def finish(self):
        if self.state.phase != "recording":
            return
        self._stop_timer()
        token = self.state.finish()
        self.mouse_capture = False
        try:
            samples = self.recorder.stop()
        except Exception as exc:
            self.state.complete(token)
            self.status.set(f"Recording not available: {exc}")
            self._buttons()
            return
        self.status.set("Transcribing locally… Existing text will be kept.")
        self._buttons()
        self.future = self.worker.submit(self.transcriber.transcribe, samples, "en")
        self.poll_id = self.root.after(35, self._poll, token, self.future)

    def _poll(self, token, future):
        self.poll_id = None
        if self.closed or token != self.state.generation:
            return
        if not future.done():
            self.poll_id = self.root.after(35, self._poll, token, future)
            return
        if not self.state.complete(token):
            return
        self.future = None
        try:
            text = future.result()
            if text.strip():
                if self.editor.get("1.0", "end-1c").strip():
                    self.editor.insert("end-1c", "\n")
                self.editor.insert("end-1c", text.strip())
                self.status.set("Ready. Review the draft; nothing has been executed.")
            else:
                self.status.set("No speech detected. Try again or type below.")
        except Exception as exc:
            self.status.set(f"Transcription unavailable: {exc}")
        self._buttons()

    def cancel(self):
        if self.state.phase == "ready":
            return
        self._stop_timer()
        if self.poll_id is not None:
            self.root.after_cancel(self.poll_id)
            self.poll_id = None
        self.recorder.cancel()
        self.state.cancel()
        self.mouse_capture = False
        if self.future is not None:
            self.future.cancel()
        self.status.set("Discarded pending capture. Existing text was kept.")
        self._buttons()

    def clear_draft(self):
        if self.state.phase == "ready":
            self.editor.delete("1.0", "end")
            self.status.set("Draft cleared.")

    def copy(self):
        if self.state.phase != "ready":
            return
        text = self.editor.get("1.0", "end-1c")
        if not text.strip():
            self.status.set("Enter some text before copying.")
            return
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
        except tk.TclError as exc:
            self.status.set(f"Copy failed: {exc}")
            return
        self.status.set("Copied to your system clipboard. Paste it yourself where you want it.")

    def review(self):
        if self.state.phase != "ready":
            return
        if self.mode.get() != "Command":
            self.status.set("Dictate mode never runs commands. Select Command deliberately to review an action.")
            return
        try:
            action = parse_command(self.editor.get("1.0", "end-1c"))
            detail = f"Save this note locally?\n\n{action.value}" if action.kind == "note" else f"Open Windows {action.value.title()}?"
            if not messagebox.askyesno("Confirm Victus action", detail, default="no", parent=self.root):
                self.status.set("Cancelled. Nothing changed.")
                return
            if action.kind == "note":
                path = save_note(self.notes_dir, action.value)
                self.status.set(f"Saved locally: {path}")
            else:
                launch_app(action.value)
                self.status.set(f"Launch requested: {action.value.title()}.")
        except (OSError, RuntimeError, ValueError) as exc:
            self.status.set(f"Action not completed: {exc}")

    def close(self):
        if self.closed:
            return
        self.cancel()
        self.closed = True
        self.worker.shutdown(wait=False, cancel_futures=True)
        self.root.destroy()


def run(model_dir: Path, notes_dir: Path, *, smoke=False) -> int:
    from .audio import LocalTranscriber, Recorder
    root = tk.Tk()
    if not smoke:
        VoiceWindow(root, Recorder(), LocalTranscriber(model_dir), notes_dir)
        root.mainloop()
        return 0
    return _smoke(root)


def _smoke(root) -> int:
    class FakeRecorder:
        def start(self):
            self.active = True
        def stop(self):
            if not self.active:
                raise RuntimeError("Recorder not active")
            self.active = False
            return object()
        def cancel(self):
            self.active = False

    class FakeTranscriber:
        def transcribe(self, samples, language):
            return "save note Windows smoke test"

    with TemporaryDirectory() as temp:
        app = VoiceWindow(root, FakeRecorder(), FakeTranscriber(), Path(temp))
        result = [False]
        original_confirm = messagebox.askyesno

        def check():
            if app.state.phase == "transcribing":
                root.after(20, check)
                return
            if app.editor.get("1.0", "end-1c") == "save note Windows smoke test":
                app.review()
                if list(Path(temp).iterdir()):
                    app.close()
                    return
                app.copy()
                copied = root.clipboard_get() == "save note Windows smoke test"
                app.mode.set("Command")
                messagebox.askyesno = lambda *args, **kwargs: False
                try:
                    app.review()
                    if list(Path(temp).iterdir()):
                        return
                    messagebox.askyesno = lambda *args, **kwargs: True
                    app.review()
                    notes = list(Path(temp).glob("*.txt"))
                    result[0] = copied and len(notes) == 1 and notes[0].read_text(encoding="utf-8").strip() == "Windows smoke test"
                finally:
                    messagebox.askyesno = original_confirm
            app.close()

        def begin():
            app.start()
            app.finish()
            check()

        root.after(0, begin)
        root.after(5000, app.close)
        root.mainloop()
        if not result[0]:
            raise RuntimeError("GUI smoke test did not complete voice preview, Copy, rejection and explicit note confirmation.")
    print("GUI smoke passed: record -> transcript -> copy; Dictate and No caused no write; explicit Yes saved the note.")
    return 0
