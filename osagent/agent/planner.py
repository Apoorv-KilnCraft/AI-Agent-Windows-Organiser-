from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from osagent.config import AgentConfig
from osagent.models import FileRecord, PlannedAction, SystemSnapshot
from osagent.tools.classifier import classify_by_extension


class Planner:
    def __init__(self, config: AgentConfig) -> None:
        self.config = config

    def classify_file(self, record: FileRecord) -> tuple[str, str]:
        if record.category:
            return record.category, "cache"
        category = classify_by_extension(record.path)
        if category is not None:
            return category, "extension_rule"
        llm_category = self._classify_with_ollama(record)
        if llm_category is not None:
            return llm_category, "ollama"
        return "other", "fallback"

    def _classify_with_ollama(self, record: FileRecord) -> str | None:
        payload = {
            "model": self.config.ollama_model,
            "stream": False,
            "prompt": (
                "Classify this file into one of these categories only: "
                "images, videos, audio, documents, archives, code, apps, other.\n"
                f"Filename: {record.name}\n"
                f"Extension: {record.extension}\n"
                f"MIME: {record.mime_type}\n"
                "Answer with one category word only."
            ),
        }
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.config.ollama_url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                parsed = json.loads(response.read().decode("utf-8"))
        except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            return None
        answer = str(parsed.get("response", "")).strip().lower()
        allowed = {"images", "videos", "audio", "documents", "archives", "code", "apps", "other"}
        return answer if answer in allowed else None

    def human_pressure_recommendation(self, snapshot: SystemSnapshot) -> str | None:
        process_lines = "\n".join(
            f"- {proc.name} pid={proc.pid} ram_mb={proc.memory_mb} cpu={proc.cpu_percent}"
            for proc in snapshot.top_processes[:8]
        )
        payload = {
            "model": self.config.ollama_model,
            "stream": False,
            "prompt": (
                "You are a Windows system assistant. Based on the snapshot below, give 3 short human recommendations "
                "ordered by priority. Focus on which apps/processes to close first, which to keep, and which file cleanups matter most. "
                "Be concise and practical.\n"
                f"CPU: {snapshot.cpu_percent}\n"
                f"Memory: {snapshot.memory_percent}\n"
                f"Disk: {snapshot.disk_percent}\n"
                f"Pressure: {snapshot.pressure_level}\n"
                f"Duplicate groups: {snapshot.duplicate_groups}\n"
                f"Duplicate bytes: {snapshot.duplicate_bytes}\n"
                f"Large files: {snapshot.large_files[:5]}\n"
                f"Stale files: {snapshot.stale_files[:5]}\n"
                f"Processes:\n{process_lines}\n"
                "Return plain text with 3 numbered lines."
            ),
        }
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self.config.ollama_url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                parsed = json.loads(response.read().decode("utf-8"))
        except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError):
            return None
        answer = str(parsed.get("response", "")).strip()
        return answer or None

    def plan_organization(self, records: list[FileRecord]) -> list[PlannedAction]:
        known: list[tuple[int, str]] = []
        unknown: list[tuple[int, FileRecord]] = []
        for index, record in enumerate(records):
            category = classify_by_extension(record.path)
            if category is None:
                unknown.append((index, record))
            else:
                known.append((index, category))

        classified: dict[int, tuple[str, str]] = {
            index: (category, "extension_rule") for index, category in known
        }

        def _classify_unknown(item: tuple[int, FileRecord]) -> tuple[int, tuple[str, str]]:
            index, record = item
            llm_category = self._classify_with_ollama(record)
            if llm_category is not None:
                return index, (llm_category, "ollama")
            return index, ("other", "fallback")

        if unknown:
            with ThreadPoolExecutor(max_workers=max(1, self.config.ollama_worker_count)) as executor:
                for index, result in executor.map(_classify_unknown, unknown):
                    classified[index] = result

        actions: list[PlannedAction] = []
        for index, record in enumerate(records):
            category, source = classified[index]
            root = self._matching_root(record.path)
            relative_path = Path(record.path).resolve().relative_to(root).as_posix() if root is not None else record.name
            actions.append(
                PlannedAction(
                    action_id=str(uuid.uuid4()),
                    action="move_file",
                    target=record.path,
                    destination=str(Path(self.config.destination_root) / category.capitalize() / relative_path),
                    reason=f"Classified as {category} using {source}",
                    confidence=0.95 if source == "extension_rule" else 0.65,
                    requires_approval=False,
                    status="pending",
                    metadata_json=json.dumps({"category": category, "source": source, "relative_path": relative_path}),
                )
            )
        return actions

    def _matching_root(self, file_path: str) -> Path | None:
        candidate = Path(file_path).resolve()
        for root in self.config.watched_paths:
            resolved = Path(root).resolve()
            if resolved == candidate or resolved in candidate.parents:
                return resolved
        return None

    def plan_suggestions(self, snapshot: SystemSnapshot) -> list[PlannedAction]:
        actions: list[PlannedAction] = []
        human_advice = self.human_pressure_recommendation(snapshot)
        if human_advice:
            actions.append(
                PlannedAction(
                    action_id=str(uuid.uuid4()),
                    action="human_recommendation",
                    target="system",
                    destination=None,
                    reason=human_advice,
                    confidence=0.9,
                    requires_approval=False,
                    status="proposed",
                    metadata_json=json.dumps({"kind": "human_recommendation"}),
                )
            )
        for process in snapshot.top_processes[:5]:
            if process.memory_mb >= 500 or process.cpu_percent >= 20:
                actions.append(
                    PlannedAction(
                        action_id=str(uuid.uuid4()),
                        action="review_close_process",
                        target=f"{process.name} (pid {process.pid})",
                        destination=None,
                        reason=f"Process uses {process.memory_mb:.1f} MB RAM and {process.cpu_percent:.1f}% CPU",
                        confidence=0.82,
                        requires_approval=True,
                        status="proposed",
                        metadata_json=json.dumps(
                            {
                                "kind": "close_process",
                                "pid": process.pid,
                                "name": process.name,
                                "memory_mb": process.memory_mb,
                                "cpu_percent": process.cpu_percent,
                            }
                        ),
                    )
                )
        if snapshot.disk_percent >= self.config.thresholds.disk_warn_percent:
            actions.append(
                PlannedAction(
                    action_id=str(uuid.uuid4()),
                    action="cleanup_recommendation",
                    target="disk",
                    destination=None,
                    reason=f"Disk usage is {snapshot.disk_percent:.1f}%",
                    confidence=0.85,
                    requires_approval=True,
                    status="proposed",
                    metadata_json=json.dumps({"kind": "disk_pressure"}),
                )
            )
        if snapshot.duplicate_groups > 0:
            actions.append(
                PlannedAction(
                    action_id=str(uuid.uuid4()),
                    action="review_duplicates",
                    target=f"{snapshot.duplicate_groups} groups",
                    destination=None,
                    reason=f"Duplicate files may reclaim {snapshot.duplicate_bytes} bytes",
                    confidence=0.88,
                    requires_approval=True,
                    status="proposed",
                    metadata_json=json.dumps({"kind": "duplicates", "duplicate_bytes": snapshot.duplicate_bytes}),
                )
            )
        for path in snapshot.large_files[:10]:
            actions.append(
                PlannedAction(
                    action_id=str(uuid.uuid4()),
                    action="review_large_file",
                    target=path,
                    destination=None,
                    reason="Large file exceeds configured threshold",
                    confidence=0.75,
                    requires_approval=True,
                    status="proposed",
                    metadata_json=json.dumps({"kind": "large_file"}),
                )
            )
        for path in snapshot.stale_files[:10]:
            actions.append(
                PlannedAction(
                    action_id=str(uuid.uuid4()),
                    action="review_stale_file",
                    target=path,
                    destination=None,
                    reason="File appears stale based on last access time",
                    confidence=0.7,
                    requires_approval=True,
                    status="proposed",
                    metadata_json=json.dumps({"kind": "stale_file"}),
                )
            )
        if snapshot.temp_dir_size_bytes > 0:
            actions.append(
                PlannedAction(
                    action_id=str(uuid.uuid4()),
                    action="review_temp_cleanup",
                    target="tempdir",
                    destination=None,
                    reason=f"Temporary files consume {snapshot.temp_dir_size_bytes} bytes",
                    confidence=0.6,
                    requires_approval=True,
                    status="proposed",
                    metadata_json=json.dumps({"kind": "temp_cleanup", "created_at": time.time()}),
                )
            )
        return sorted(actions, key=lambda item: (-item.confidence, item.action))
