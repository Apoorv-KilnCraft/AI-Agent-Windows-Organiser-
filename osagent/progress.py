from __future__ import annotations

import sys
import threading
from dataclasses import dataclass


@dataclass
class ProgressUpdate:
    phase: str
    current: int
    total: int | None = None
    message: str = ""
    style: str = "detailed"


class ProgressReporter:
    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._last_line_length = 0
        self._lock = threading.Lock()

    def emit(self, update: ProgressUpdate) -> None:
        if not self.enabled:
            return
        with self._lock:
            parts = [update.phase]
            message = self._truncate(update.message, 28 if update.style == "detailed" else 18)
            if update.total is not None and update.total > 0:
                percent = int((update.current / update.total) * 100)
                width = 24
                filled = min(width, int(width * update.current / update.total))
                bar = f"[{'=' * filled}{'.' * (width - filled)}]"
                parts.append(f"{bar} {percent:3d}%")
                parts.append(f"{update.current}/{update.total}")
            elif update.style != "phase":
                parts.append(f"{update.current}")
            if message:
                parts.append(message)

            line = "  ".join(parts)
            padding = max(0, self._last_line_length - len(line))
            sys.stderr.write("\r" + line + (" " * padding))
            sys.stderr.flush()
            self._last_line_length = len(line)

    def finish(self, message: str = "Done") -> None:
        if not self.enabled:
            return
        with self._lock:
            final_line = "[done] " + message
            sys.stderr.write("\r" + final_line + " " * max(0, self._last_line_length - len(final_line)) + "\n\n")
            sys.stderr.flush()
            self._last_line_length = 0

    def phase_callback(self):
        state = {"last_phase": None, "last_percent_bucket": -1}

        def _callback(update: ProgressUpdate) -> None:
            total = update.total or 0
            percent_bucket = -1 if total <= 0 else min(100, int((update.current / total) * 100) // 10 * 10)
            should_emit = update.phase != state["last_phase"] or percent_bucket != state["last_percent_bucket"] or update.current == total
            if should_emit:
                state["last_phase"] = update.phase
                state["last_percent_bucket"] = percent_bucket
                self.emit(
                    ProgressUpdate(
                        phase=update.phase,
                        current=update.current,
                        total=update.total,
                        message=update.message,
                        style="phase",
                    )
                )

        return _callback

    @staticmethod
    def _truncate(message: str, max_len: int) -> str:
        if len(message) <= max_len:
            return message
        return message[: max_len - 3] + "..."
