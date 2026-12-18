from __future__ import annotations

import threading
import time
from pathlib import Path

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from osagent.agent.service import AgentService


class DownloadsEventHandler(FileSystemEventHandler):
    def __init__(self, service: AgentService) -> None:
        self.service = service

    def on_created(self, event) -> None:  # type: ignore[override]
        if event.is_directory:
            return
        time.sleep(0.2)
        snapshot = self.service.system_snapshot(path=str(Path(event.src_path).parent))
        if snapshot.pressure_level == "high":
            time.sleep(self.service.config.throttle_sleep_seconds)
        self.service.organize(path=str(Path(event.src_path).parent), apply=True)


def run_watcher(service: AgentService, stop_event: threading.Event | None = None) -> None:
    observer = start_watcher(service)
    try:
        while True:
            if stop_event is not None and stop_event.is_set():
                break
            time.sleep(0.5)
    finally:
        stop_watcher(observer)


def start_watcher(service: AgentService) -> Observer:
    observer = Observer()
    handler = DownloadsEventHandler(service)
    for path in service.config.watched_paths:
        observer.schedule(handler, path, recursive=False)
    observer.start()
    return observer


def stop_watcher(observer: Observer) -> None:
    observer.stop()
    observer.join()
