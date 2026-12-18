from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path


def _default_parallelism() -> int:
    cpu_count = os.cpu_count() or 4
    return max(4, min(16, cpu_count * 2))


def _default_downloads() -> str:
    return str(Path.home() / "Downloads")


def _default_destination_root() -> str:
    return str(Path.home() / "Organized")


@dataclass
class Thresholds:
    stale_days: int = 30
    large_file_mb: int = 500
    disk_warn_percent: int = 85
    cpu_pause_percent: int = 85
    memory_pause_percent: int = 85
    duplicate_candidate_min_size_kb: int = 64


@dataclass
class AgentConfig:
    watched_paths: list[str] = field(default_factory=lambda: [_default_downloads()])
    destination_root: str = field(default_factory=_default_destination_root)
    ollama_model: str = "phi3"
    ollama_url: str = "http://127.0.0.1:11434/api/generate"
    auto_organize_safe_moves: bool = True
    db_path: str = field(default_factory=lambda: str(Path.home() / ".osagent" / "osagent.db"))
    thresholds: Thresholds = field(default_factory=Thresholds)
    ignored_paths: list[str] = field(default_factory=list)
    worker_count: int = field(default_factory=_default_parallelism)
    ollama_worker_count: int = 2
    snapshot_interval_seconds: int = 300
    throttle_sleep_seconds: float = 1.0
    notifications_enabled: bool = True
    daemon_poll_seconds: int = 300

    @classmethod
    def default(cls) -> "AgentConfig":
        return cls()


def default_config_path() -> Path:
    return Path.home() / ".osagent" / "config.json"


def ensure_config(path: Path | None = None) -> AgentConfig:
    config_path = path or default_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    if not config_path.exists():
        config = AgentConfig.default()
        config_path.write_text(json.dumps(asdict(config), indent=2), encoding="utf-8")
        return config

    payload = json.loads(config_path.read_text(encoding="utf-8"))
    payload["thresholds"] = Thresholds(**payload.get("thresholds", {}))
    return AgentConfig(**payload)


def load_config_payload(path: Path | None = None) -> dict[str, object]:
    config_path = path or default_config_path()
    ensure_config(config_path)
    return json.loads(config_path.read_text(encoding="utf-8"))


def save_config_payload(payload: dict[str, object], path: Path | None = None) -> None:
    config_path = path or default_config_path()
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def get_config_value(payload: dict[str, object], dotted_key: str) -> object:
    current: object = payload
    for part in dotted_key.split("."):
        if not isinstance(current, dict) or part not in current:
            raise KeyError(dotted_key)
        current = current[part]
    return current


def set_config_value(payload: dict[str, object], dotted_key: str, value: object) -> dict[str, object]:
    current = payload
    parts = dotted_key.split(".")
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    current[parts[-1]] = value
    return payload


def parse_config_value(raw: str) -> object:
    stripped = raw.strip()
    if stripped.lower() in {"true", "false"}:
        return stripped.lower() == "true"
    try:
        return json.loads(stripped)
    except json.JSONDecodeError:
        return raw


def expand_path(value: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(value))).resolve()
