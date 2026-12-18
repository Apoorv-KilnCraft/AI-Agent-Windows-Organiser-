from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from osagent.agent.service import AgentService
from osagent.models import ProcessRecord


def test_organize_dry_run_records_actions_without_moving(app_config, store) -> None:
    downloads = Path(app_config.watched_paths[0])
    file_path = downloads / "photo.jpg"
    file_path.write_text("image-data", encoding="utf-8")

    service = AgentService(app_config, store)
    actions, results = service.organize(str(downloads), apply=False)

    assert len(actions) == 1
    assert results == []
    assert file_path.exists()


def test_organize_apply_moves_file(app_config, store) -> None:
    downloads = Path(app_config.watched_paths[0])
    file_path = downloads / "photo.jpg"
    file_path.write_text("image-data", encoding="utf-8")

    service = AgentService(app_config, store)
    actions, results = service.organize(str(downloads), apply=True)

    assert len(actions) == 1
    assert len(results) == 1
    assert not file_path.exists()
    moved = Path(results[0].destination or "")
    assert moved.exists()
    assert moved.parent.name == "Images"


def test_organize_preserves_relative_subfolders(app_config, store) -> None:
    downloads = Path(app_config.watched_paths[0])
    nested = downloads / "Telegram Desktop"
    nested.mkdir()
    file_path = nested / "clip.mp4"
    file_path.write_text("video-data", encoding="utf-8")

    service = AgentService(app_config, store)
    _, results = service.organize(str(downloads), apply=True)

    moved = Path(results[0].destination or "")
    assert moved.exists()
    assert moved.parts[-2:] == ("Telegram Desktop", "clip.mp4")


def test_restore_moves_file_back_to_original_location(app_config, store) -> None:
    downloads = Path(app_config.watched_paths[0])
    nested = downloads / "Telegram Desktop"
    nested.mkdir()
    file_path = nested / "clip.mp4"
    file_path.write_text("video-data", encoding="utf-8")

    service = AgentService(app_config, store)
    actions, results = service.organize(str(downloads), apply=True)
    restored = service.restore(action_id=actions[0].action_id)

    assert restored[0].success
    assert file_path.exists()
    assert not Path(results[0].destination or "").exists()


def test_suggest_records_recommendations(app_config, store) -> None:
    downloads = Path(app_config.watched_paths[0])
    old_file = downloads / "old.bin"
    old_file.write_bytes(b"x" * (2 * 1024 * 1024))

    service = AgentService(app_config, store)
    actions = service.suggest(str(downloads))

    assert actions
    assert any(action.requires_approval for action in actions)


def test_reject_and_ignore_feedback_are_recorded(app_config, store) -> None:
    downloads = Path(app_config.watched_paths[0])
    file_path = downloads / "photo.jpg"
    file_path.write_text("image-data", encoding="utf-8")

    service = AgentService(app_config, store)
    actions, _ = service.organize(str(downloads), apply=False)
    result = service.reject(actions[0].action_id)
    ignored = service.ignore(str(downloads))

    assert result.success
    assert ignored.success
    assert str(downloads.resolve()) in store.list_ignored_paths()


def test_stats_summary_includes_top_processes(app_config, store) -> None:
    service = AgentService(app_config, store)
    fake_processes = [ProcessRecord(pid=123, name="chrome.exe", cpu_percent=12.0, memory_mb=2048.0, status="running")]
    with patch("osagent.tools.system_monitor.top_processes", return_value=fake_processes):
        summary = service.stats_summary(str(Path(app_config.watched_paths[0])))

    assert summary["top_processes"][0]["name"] == "chrome.exe"


def test_close_process_dry_run(app_config, store) -> None:
    service = AgentService(app_config, store)
    result = service.close_process(9999, dry_run=True)

    assert result.success
    assert "Would terminate" in result.message


def test_suggest_summary_includes_human_recommendation(app_config, store) -> None:
    service = AgentService(app_config, store)
    with patch.object(service.planner, "human_pressure_recommendation", return_value="1. Close Chrome first\n2. Pause Docker\n3. Keep VS Code"):
        summary = service.suggest_summary(str(Path(app_config.watched_paths[0])))

    assert summary["total_actions"] >= 1
    assert any("Close Chrome first" in item["reason"] for item in summary["top_actions"])


def test_scan_uses_cached_metadata_for_unchanged_files(app_config, store) -> None:
    downloads = Path(app_config.watched_paths[0])
    file_path = downloads / "photo.jpg"
    file_path.write_text("image-data", encoding="utf-8")

    service = AgentService(app_config, store)
    first_records = service.scan(str(downloads))
    first_records[0].category = "images"
    store.upsert_file_record(first_records[0])
    store.commit()

    with patch("osagent.tools.filesystem.mimetypes.guess_type", side_effect=RuntimeError("cache not used")):
        cached_records = service.scan(str(downloads))

    assert len(cached_records) == 1
    assert cached_records[0].category == "images"
