from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import time
import shutil

from osagent.agent.executor import Executor
from osagent.agent.insights import build_scan_summary, summarize_actions, summarize_snapshot
from osagent.agent.planner import Planner
from osagent.config import AgentConfig, expand_path
from osagent.memory.store import MemoryStore
from osagent.models import ExecutionResult, FileRecord, PlannedAction, ScanSummary, SystemSnapshot
from osagent.progress import ProgressUpdate
from osagent.tools.filesystem import group_duplicates, scan_directory
from osagent.tools.system_monitor import build_system_snapshot


class AgentService:
    def __init__(self, config: AgentConfig, store: MemoryStore) -> None:
        self.config = config
        self.store = store
        self.planner = Planner(config)
        self.executor = Executor(config, store)

    def _throttle_if_needed(self, snapshot: SystemSnapshot | None = None) -> None:
        current = snapshot or self.system_snapshot()
        if (
            current.cpu_percent >= self.config.thresholds.cpu_pause_percent
            or current.memory_percent >= self.config.thresholds.memory_pause_percent
        ):
            time.sleep(self.config.throttle_sleep_seconds)

    def _ignored(self) -> set[str]:
        ignored = set(self.config.ignored_paths)
        ignored.update(self.store.list_ignored_paths())
        return {str(Path(path).resolve()) for path in ignored}

    def scan(self, path: str | None = None, progress_callback=None) -> list[FileRecord]:
        target = str(expand_path(path or self.config.watched_paths[0]))
        records = scan_directory(
            target,
            self._ignored(),
            progress_callback=progress_callback,
            worker_count=self.config.worker_count,
            cache_lookup=self.store.get_cached_file_record,
            cache_store=self.store.upsert_file_record,
            cache_purge=self.store.purge_missing_cached_paths,
        )
        self.store.commit()
        return records

    def scan_summary(self, path: str | None = None, progress_callback=None) -> ScanSummary:
        target = str(expand_path(path or self.config.watched_paths[0]))
        records = self.scan(target, progress_callback=progress_callback)
        return build_scan_summary(target, records)

    def organize(
        self,
        path: str | None = None,
        apply: bool = False,
        progress_callback=None,
    ) -> tuple[list[PlannedAction], list[ExecutionResult]]:
        records = self.scan(path, progress_callback=progress_callback)
        resource_snapshot = self.system_snapshot(path, progress_callback=None)
        self._throttle_if_needed(resource_snapshot)
        if progress_callback is not None:
            progress_callback(ProgressUpdate(phase="Planning", current=0, total=max(len(records), 1), message="classifying files"))
        actions = self.planner.plan_organization(records)
        for record, action in zip(records, actions):
            destination_parent = Path(action.destination or "").parent.name
            record.category = destination_parent.lower()
            learned = self.store.learned_destination(record.category)
            if learned:
                action.destination = str(Path(learned) / Path(action.target).name)
                action.reason = f"{action.reason}; learned destination"
            self.store.upsert_file_record(record)
        self.store.commit()
        if progress_callback is not None:
            progress_callback(ProgressUpdate(phase="Planning", current=len(actions), total=max(len(actions), 1), message="plan ready"))
        results: list[ExecutionResult] = []
        total_actions = len(actions)
        for action in actions:
            self.store.record_action(action)
        if apply and self.config.auto_organize_safe_moves and total_actions:
            with ThreadPoolExecutor(max_workers=max(1, self.config.worker_count)) as executor:
                for index, result in enumerate(executor.map(self.executor.execute, actions), start=1):
                    results.append(result)
                    if progress_callback is not None:
                        progress_callback(
                            ProgressUpdate(
                                phase="Executing",
                                current=index,
                                total=total_actions,
                                message=Path(result.target).name,
                            )
                        )
        elif total_actions and progress_callback is not None:
            for index, action in enumerate(actions, start=1):
                progress_callback(
                    ProgressUpdate(
                        phase="Queued",
                        current=index,
                        total=total_actions,
                        message=Path(action.target).name,
                    )
                )
        return actions, results

    def organize_summary(self, path: str | None = None, apply: bool = False, progress_callback=None) -> tuple[dict[str, object], list[ExecutionResult]]:
        actions, results = self.organize(path, apply=apply, progress_callback=progress_callback)
        return summarize_actions(actions), results

    def system_snapshot(self, path: str | None = None, progress_callback=None) -> SystemSnapshot:
        records = self.scan(path, progress_callback=progress_callback)
        duplicates = group_duplicates(
            [record.path for record in records if record.size >= self.config.thresholds.duplicate_candidate_min_size_kb * 1024],
            progress_callback=None,
            worker_count=self.config.worker_count,
        )
        duplicate_bytes = 0
        for paths in duplicates.values():
            if len(paths) > 1:
                duplicate_bytes += (len(paths) - 1) * Path(paths[0]).stat().st_size
        snapshot = build_system_snapshot(self.config, records, progress_callback=progress_callback)
        snapshot.duplicate_groups = len(duplicates)
        snapshot.duplicate_bytes = duplicate_bytes
        self.store.record_snapshot(snapshot)
        return snapshot

    def stats_summary(self, path: str | None = None, progress_callback=None) -> dict[str, object]:
        snapshot = self.system_snapshot(path, progress_callback=progress_callback)
        return summarize_snapshot(snapshot, self.store.recent_snapshots())

    def duplicates(self, path: str | None = None, progress_callback=None) -> dict[str, list[str]]:
        records = self.scan(path, progress_callback=progress_callback)
        return group_duplicates(
            [record.path for record in records],
            progress_callback=progress_callback,
            worker_count=self.config.worker_count,
        )

    def suggest(self, path: str | None = None, progress_callback=None) -> list[PlannedAction]:
        snapshot = self.system_snapshot(path, progress_callback=progress_callback)
        actions = self.planner.plan_suggestions(snapshot)
        feedback = self.store.feedback_summary()
        total_actions = len(actions)
        for index, action in enumerate(actions, start=1):
            if feedback.get("reject", 0) > feedback.get("approve", 0):
                action.confidence = max(0.3, action.confidence - 0.1)
                action.reason = f"{action.reason}; cautious mode from user feedback"
            self.store.record_action(action)
            if progress_callback is not None and total_actions:
                progress_callback(
                    ProgressUpdate(
                        phase="Suggestions",
                        current=index,
                        total=total_actions,
                        message=action.action,
                    )
                )
        return actions

    def approve(self, action_id: str, execute: bool = True) -> ExecutionResult:
        action = self.store.get_action(action_id)
        if action is None:
            raise ValueError(f"No action found for {action_id}")
        self.store.approve_action(action_id)
        if not execute:
            self.store.record_feedback(
                "approve",
                action_id=action.action_id,
                target=action.target,
                category=Path(action.destination).parent.name.lower() if action.destination else None,
                destination=str(Path(action.destination).parent) if action.destination else None,
            )
            return ExecutionResult(
                action_id=action.action_id,
                action=action.action,
                target=action.target,
                destination=action.destination,
                success=True,
                message="Approved only",
            )
        result = self.executor.execute(action)
        self.store.record_feedback(
            "approve",
            action_id=action.action_id,
            target=action.target,
            category=Path(action.destination).parent.name.lower() if action.destination else None,
            destination=str(Path(action.destination).parent) if action.destination else None,
        )
        return result

    def reject(self, action_id: str) -> ExecutionResult:
        action = self.store.get_action(action_id)
        if action is None:
            raise ValueError(f"No action found for {action_id}")
        self.store.update_action_status(action_id, "rejected")
        self.store.record_feedback("reject", action_id=action_id, target=action.target)
        return ExecutionResult(action_id=action_id, action=action.action, target=action.target, success=True, message="Rejected", destination=action.destination)

    def ignore(self, target: str) -> ExecutionResult:
        resolved = str(Path(target).resolve())
        self.store.add_ignored_path(resolved)
        self.store.record_feedback("ignore", target=resolved)
        return ExecutionResult(action_id="", action="ignore_path", target=resolved, success=True, message="Path ignored")

    def suggest_summary(self, path: str | None = None, progress_callback=None) -> dict[str, object]:
        actions = self.suggest(path, progress_callback=progress_callback)
        ranked = sorted(actions, key=lambda item: (item.requires_approval, -item.confidence, item.action))
        return {
            "total_actions": len(ranked),
            "top_actions": [
                {
                    "action_id": action.action_id,
                    "action": action.action,
                    "target": action.target,
                    "reason": action.reason,
                    "confidence": round(action.confidence, 2),
                    "requires_approval": action.requires_approval,
                }
                for action in ranked[:12]
            ],
        }

    def restore_report(self, limit: int = 20) -> dict[str, object]:
        moves = self.store.recent_completed_moves(limit=limit)
        return {
            "total_moves": len(moves),
            "restore_examples": [
                {
                    "action_id": move["action_id"],
                    "current_location": move["destination"],
                    "restore_to": move["target"],
                    "created_at": move["created_at"],
                }
                for move in moves
            ],
        }

    def restore(self, action_id: str | None = None, last: int | None = None, dry_run: bool = False) -> list[ExecutionResult]:
        if action_id:
            selected = [self.store.completed_move_by_action_id(action_id)]
        else:
            selected = self.store.recent_completed_moves(limit=last or 1)
        moves = [move for move in selected if move is not None]
        results: list[ExecutionResult] = []
        for move in moves:
            source = Path(str(move["destination"]))
            destination = Path(str(move["target"]))
            destination.parent.mkdir(parents=True, exist_ok=True)
            if dry_run:
                results.append(
                    ExecutionResult(
                        action_id=str(move["action_id"]),
                        action="restore_move",
                        target=str(source),
                        destination=str(destination),
                        success=True,
                        message="Dry run only",
                    )
                )
                continue
            if not source.exists():
                results.append(
                    ExecutionResult(
                        action_id=str(move["action_id"]),
                        action="restore_move",
                        target=str(source),
                        destination=str(destination),
                        success=False,
                        message="Source file no longer exists",
                    )
                )
                continue
            shutil.move(str(source), str(destination))
            self.store.update_action_status(str(move["action_id"]), "restored")
            results.append(
                ExecutionResult(
                    action_id=str(move["action_id"]),
                    action="restore_move",
                    target=str(source),
                    destination=str(destination),
                    success=True,
                    message="Restored",
                )
            )
        return results

    def close_process(self, pid: int, dry_run: bool = False) -> ExecutionResult:
        action = PlannedAction(
            action_id=f"close-{pid}",
            action="close_process",
            target=f"pid {pid}",
            destination=None,
            reason="Manual process close request",
            confidence=0.9,
            requires_approval=False,
            status="pending",
            metadata_json=json.dumps({"pid": pid, "name": f"pid {pid}"}),
        )
        return self.executor.execute(action, dry_run=dry_run)
