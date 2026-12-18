from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ProcessRecord:
    pid: int
    name: str
    cpu_percent: float
    memory_mb: float
    executable: str | None = None
    status: str | None = None


@dataclass
class FileRecord:
    path: str
    name: str
    extension: str
    size: int
    modified_time: float
    accessed_time: float
    created_time: float
    mime_type: str | None = None
    category: str | None = None
    sha256: str | None = None


@dataclass
class SystemSnapshot:
    cpu_percent: float
    memory_percent: float
    disk_percent: float
    disk_free_bytes: int
    temp_dir_size_bytes: int
    large_files: list[str] = field(default_factory=list)
    stale_files: list[str] = field(default_factory=list)
    duplicate_groups: int = 0
    duplicate_bytes: int = 0
    pressure_level: str = "normal"
    top_processes: list[ProcessRecord] = field(default_factory=list)


@dataclass
class PlannedAction:
    action_id: str
    action: str
    target: str
    destination: str | None
    reason: str
    confidence: float
    requires_approval: bool
    status: str = "pending"
    metadata_json: str = "{}"


@dataclass
class ExecutionResult:
    action_id: str
    action: str
    target: str
    success: bool
    message: str
    destination: str | None = None


@dataclass
class ScanSummary:
    scanned_path: str
    total_files: int
    total_bytes: int
    category_counts: dict[str, int] = field(default_factory=dict)
    sample_files: list[str] = field(default_factory=list)
