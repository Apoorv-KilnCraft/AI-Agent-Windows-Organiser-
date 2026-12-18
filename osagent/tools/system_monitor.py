from __future__ import annotations

import os
import tempfile
import time
from pathlib import Path

import psutil

from osagent.config import AgentConfig, expand_path
from osagent.models import FileRecord, ProcessRecord, SystemSnapshot
from osagent.progress import ProgressUpdate


def temp_dir_size_bytes(progress_callback=None) -> int:
    total = 0
    temp_dir = Path(tempfile.gettempdir())
    processed = 0
    for root, _, files in os.walk(temp_dir):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
            processed += 1
            if progress_callback is not None and (processed == 1 or processed % 100 == 0):
                progress_callback(
                    ProgressUpdate(
                        phase="Temp scan",
                        current=processed,
                        message=f"last file: {name}",
                    )
                )
    return total


def top_processes(limit: int = 8) -> list[ProcessRecord]:
    processes: list[ProcessRecord] = []
    for process in psutil.process_iter(["pid", "name", "memory_info", "exe", "status"]):
        try:
            memory_info = process.info.get("memory_info")
            memory_mb = 0.0 if memory_info is None else float(memory_info.rss) / (1024 * 1024)
            cpu_percent = float(process.cpu_percent(interval=0.0))
            processes.append(
                ProcessRecord(
                    pid=int(process.info["pid"]),
                    name=str(process.info.get("name") or "unknown"),
                    cpu_percent=cpu_percent,
                    memory_mb=round(memory_mb, 1),
                    executable=None if process.info.get("exe") is None else str(process.info.get("exe")),
                    status=None if process.info.get("status") is None else str(process.info.get("status")),
                )
            )
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    ranked = sorted(processes, key=lambda item: (item.memory_mb, item.cpu_percent), reverse=True)
    return ranked[:limit]


def build_system_snapshot(config: AgentConfig, files: list[FileRecord], progress_callback=None) -> SystemSnapshot:
    disk_root = expand_path(config.watched_paths[0]).anchor or str(Path.home().anchor)
    disk = psutil.disk_usage(disk_root)
    now = time.time()
    large_file_cutoff = config.thresholds.large_file_mb * 1024 * 1024
    stale_age_seconds = config.thresholds.stale_days * 24 * 60 * 60

    if progress_callback is not None:
        progress_callback(ProgressUpdate(phase="Analyzing", current=1, total=3, message="files", style="phase"))

    large_files = [record.path for record in files if record.size >= large_file_cutoff]
    stale_files = [record.path for record in files if now - record.accessed_time >= stale_age_seconds]
    if progress_callback is not None:
        progress_callback(ProgressUpdate(phase="Analyzing", current=2, total=3, message="temp usage", style="phase"))

    pressure_level = "normal"
    if disk.percent >= config.thresholds.disk_warn_percent or psutil.virtual_memory().percent >= config.thresholds.memory_pause_percent:
        pressure_level = "high"
    elif psutil.cpu_percent(interval=0.1) >= config.thresholds.cpu_pause_percent:
        pressure_level = "elevated"

    snapshot = SystemSnapshot(
        cpu_percent=psutil.cpu_percent(interval=0.1),
        memory_percent=psutil.virtual_memory().percent,
        disk_percent=disk.percent,
        disk_free_bytes=disk.free,
        temp_dir_size_bytes=temp_dir_size_bytes(progress_callback=progress_callback),
        large_files=large_files,
        stale_files=stale_files,
        pressure_level=pressure_level,
        top_processes=top_processes(),
    )
    if progress_callback is not None:
        progress_callback(ProgressUpdate(phase="Analyzing", current=3, total=3, message="top processes", style="phase"))
    return snapshot
