from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

from osagent.agent.service import AgentService
from osagent.interfaces.notify import send_notification, write_review_report
from osagent.interfaces.watcher import start_watcher, stop_watcher
from osagent.memory.store import MemoryStore


def _pid_file(config_path: Path) -> Path:
    return config_path.parent / "daemon.pid"


def daemon_status(config_path: Path) -> dict[str, object]:
    pid_file = _pid_file(config_path)
    if not pid_file.exists():
        return {"running": False}
    pid = int(pid_file.read_text(encoding="utf-8").strip())
    running = _pid_exists(pid)
    return {"running": running, "pid": pid}


def _pid_exists(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def daemon_start(config_path: Path) -> dict[str, object]:
    status = daemon_status(config_path)
    if status.get("running"):
        return {"message": "Daemon already running", **status}
    creationflags = 0x00000008 | 0x00000200
    process = subprocess.Popen(
        [sys.executable, "-m", "osagent", "--config", str(config_path), "daemon", "run"],
        creationflags=creationflags,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        stdin=subprocess.DEVNULL,
        cwd=str(Path.cwd()),
    )
    _pid_file(config_path).write_text(str(process.pid), encoding="utf-8")
    return {"message": "Daemon started", "pid": process.pid}


def daemon_stop(config_path: Path) -> dict[str, object]:
    pid_file = _pid_file(config_path)
    if not pid_file.exists():
        return {"message": "Daemon not running", "running": False}
    pid = int(pid_file.read_text(encoding="utf-8").strip())
    try:
        os.kill(pid, 9)
    except OSError:
        pass
    if pid_file.exists():
        pid_file.unlink()
    return {"message": "Daemon stopped", "pid": pid, "running": False}


def daemon_run(service: AgentService, store: MemoryStore, config_path: Path) -> None:
    report_dir = config_path.parent / "reports"
    observer = start_watcher(service)

    def tick() -> None:
        summary = service.suggest_summary()
        review_items = list(summary.get("top_actions", []))
        pending = [item for item in review_items if item.get("requires_approval")]
        if pending and service.config.notifications_enabled:
            report_lines = []
            for item in pending[:8]:
                report_lines.extend(
                    [
                        f"{item['action_id']} | {item['action']} | {item['target']}",
                        f"reason: {item['reason']}",
                        "",
                    ]
                )
            report = write_review_report(report_dir, "OsAgent Pending Review", report_lines)
            send_notification(
                "OsAgent needs approval",
                f"{len(pending)} actions need review. Click to open the report.",
                click_path=str(report),
            )

    last_tick = 0.0
    try:
        while True:
            now = time.time()
            if now - last_tick >= service.config.daemon_poll_seconds:
                tick()
                last_tick = now
            time.sleep(1.0)
    finally:
        stop_watcher(observer)
