from __future__ import annotations

from pathlib import Path

from osagent.agent.service import AgentService
from osagent.interfaces.watcher import DownloadsEventHandler


class FakeEvent:
    def __init__(self, src_path: str, is_directory: bool = False) -> None:
        self.src_path = src_path
        self.is_directory = is_directory


def test_watcher_created_event_organizes_file(app_config, store) -> None:
    downloads = Path(app_config.watched_paths[0])
    file_path = downloads / "photo.jpg"
    file_path.write_text("image-data", encoding="utf-8")

    service = AgentService(app_config, store)
    handler = DownloadsEventHandler(service)
    handler.on_created(FakeEvent(str(file_path)))

    assert not file_path.exists()
    moved = Path(app_config.destination_root) / "Images" / "photo.jpg"
    assert moved.exists()
