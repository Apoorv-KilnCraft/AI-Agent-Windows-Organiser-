from __future__ import annotations

import pytest

from osagent.agent.executor import Executor
from osagent.models import PlannedAction


def test_executor_rejects_unapproved_sensitive_action(app_config, store) -> None:
    executor = Executor(app_config, store)
    action = PlannedAction(
        action_id="sensitive-1",
        action="review_large_file",
        target="C:\\temp\\large.bin",
        destination=None,
        reason="Too large",
        confidence=0.8,
        requires_approval=True,
        status="proposed",
    )
    store.record_action(action)

    with pytest.raises(ValueError):
        executor.execute(action)


def test_executor_allows_approved_sensitive_action(app_config, store) -> None:
    executor = Executor(app_config, store)
    action = PlannedAction(
        action_id="sensitive-2",
        action="review_large_file",
        target="C:\\temp\\large.bin",
        destination=None,
        reason="Too large",
        confidence=0.8,
        requires_approval=True,
        status="proposed",
    )
    store.record_action(action)
    store.approve_action(action.action_id)

    result = executor.execute(action)

    assert result.success
    assert "manual review" in result.message.lower()
