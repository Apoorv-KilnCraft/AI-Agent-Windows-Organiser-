from __future__ import annotations

from pathlib import Path

import pytest

from osagent.config import AgentConfig, Thresholds
from osagent.memory.store import MemoryStore


@pytest.fixture()
def app_config(tmp_path: Path) -> AgentConfig:
    watched = tmp_path / "Downloads"
    watched.mkdir()
    destination = tmp_path / "Organized"
    db_path = tmp_path / "osagent.db"
    return AgentConfig(
        watched_paths=[str(watched)],
        destination_root=str(destination),
        db_path=str(db_path),
        thresholds=Thresholds(stale_days=1, large_file_mb=1, disk_warn_percent=1),
    )


@pytest.fixture()
def store(app_config: AgentConfig) -> MemoryStore:
    memory = MemoryStore(app_config.db_path)
    yield memory
    memory.close()
