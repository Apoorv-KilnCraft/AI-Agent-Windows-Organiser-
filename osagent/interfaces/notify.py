from __future__ import annotations

import subprocess
import sys
from pathlib import Path

try:
    from win10toast_click import ToastNotifier
except Exception:  # pragma: no cover
    ToastNotifier = None


def _open_path(path: str) -> None:
    target = Path(path)
    if target.exists():
        subprocess.Popen(["notepad.exe", str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def send_notification(title: str, message: str, click_path: str | None = None) -> bool:
    if ToastNotifier is None:
        return False
    toaster = ToastNotifier()
    callback = None
    if click_path is not None:
        callback = lambda: _open_path(click_path)
    try:
        toaster.show_toast(title, message, duration=8, threaded=True, callback_on_click=callback)
        return True
    except Exception:
        return False


def write_review_report(base_dir: Path, title: str, lines: list[str]) -> Path:
    base_dir.mkdir(parents=True, exist_ok=True)
    report_path = base_dir / "pending_review.txt"
    content = [title, "", *lines]
    report_path.write_text("\n".join(content), encoding="utf-8")
    return report_path
