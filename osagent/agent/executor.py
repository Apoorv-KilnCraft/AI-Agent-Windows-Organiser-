from __future__ import annotations

import json
from pathlib import Path

import psutil

from osagent.config import AgentConfig
from osagent.memory.store import MemoryStore
from osagent.models import ExecutionResult, PlannedAction
from osagent.tools.filesystem import is_path_within, move_file, safe_destination


ALLOWED_ACTIONS = {
    "move_file",
    "cleanup_recommendation",
    "review_large_file",
    "review_stale_file",
    "review_temp_cleanup",
    "review_duplicates",
    "review_close_process",
    "close_process",
    "human_recommendation",
}


class Executor:
    def __init__(self, config: AgentConfig, store: MemoryStore) -> None:
        self.config = config
        self.store = store

    def validate(self, action: PlannedAction) -> None:
        if action.action not in ALLOWED_ACTIONS:
            raise ValueError(f"Unknown action: {action.action}")
        if action.action == "move_file":
            if not is_path_within(action.target, self.config.watched_paths):
                raise ValueError(f"Target outside watched roots: {action.target}")
            if action.destination is None:
                raise ValueError("Move action missing destination")
            destination_root = str(Path(self.config.destination_root).resolve())
            if not is_path_within(action.destination, [destination_root]):
                raise ValueError(f"Destination outside managed root: {action.destination}")
        elif action.requires_approval and not self.store.is_action_approved(action.action_id):
            raise ValueError(f"Action {action.action_id} requires approval")

    def execute(self, action: PlannedAction, dry_run: bool = False) -> ExecutionResult:
        self.validate(action)
        if action.action == "move_file":
            if dry_run:
                return ExecutionResult(
                    action_id=action.action_id,
                    action=action.action,
                    target=action.target,
                    destination=action.destination,
                    success=True,
                    message="Dry run only",
                )
            metadata = json.loads(action.metadata_json or "{}")
            relative_path = str(metadata.get("relative_path") or Path(action.target).name)
            category = Path(action.destination or "").parts[-2] if action.destination else "Other"
            destination = safe_destination(
                self.config.destination_root,
                category,
                relative_path,
            )
            result = move_file(action.target, destination)
            result.action_id = action.action_id
            self.store.complete_move_action(action.action_id, destination)
            return result

        if action.action in {"review_close_process", "close_process"}:
            metadata = json.loads(action.metadata_json or "{}")
            pid = int(metadata.get("pid", 0))
            name = str(metadata.get("name", action.target))
            if dry_run:
                return ExecutionResult(
                    action_id=action.action_id,
                    action="close_process",
                    target=name,
                    destination=None,
                    success=True,
                    message=f"Would terminate pid {pid}",
                )
            process = psutil.Process(pid)
            process.terminate()
            self.store.update_action_status(action.action_id, "completed")
            return ExecutionResult(
                action_id=action.action_id,
                action="close_process",
                target=name,
                destination=None,
                success=True,
                message=f"Terminated pid {pid}",
            )

        self.store.update_action_status(action.action_id, "acknowledged")
        return ExecutionResult(
            action_id=action.action_id,
            action=action.action,
            target=action.target,
            destination=action.destination,
            success=True,
            message="Action acknowledged; manual review required",
        )
