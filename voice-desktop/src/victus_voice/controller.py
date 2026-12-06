"""Small capture lifecycle: a cancelled background result cannot revive a draft."""
from dataclasses import dataclass


@dataclass
class CaptureState:
    phase: str = "ready"
    generation: int = 0
    mode: str = "Dictate"

    def begin(self, mode: str) -> int:
        if self.phase != "ready" or mode not in {"Dictate", "Command"}:
            raise ValueError("Capture is busy or mode is invalid.")
        self.generation += 1
        self.phase = "recording"
        self.mode = mode
        return self.generation

    def finish(self) -> int:
        if self.phase != "recording":
            raise ValueError("No capture to finish.")
        self.phase = "transcribing"
        return self.generation

    def complete(self, generation: int) -> bool:
        if self.phase != "transcribing" or generation != self.generation:
            return False
        self.phase = "ready"
        return True

    def cancel(self) -> None:
        self.generation += 1
        self.phase = "ready"
