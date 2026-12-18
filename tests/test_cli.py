from __future__ import annotations

import json
from pathlib import Path

from osagent.interfaces.cli import main


def test_cli_init_creates_config(tmp_path: Path, capsys) -> None:
    config_path = tmp_path / "config.json"

    exit_code = main(["--config", str(config_path), "init"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == 0
    assert config_path.exists()
    assert payload["config_path"] == str(config_path.resolve())


def test_cli_scan_outputs_json(tmp_path: Path, capsys) -> None:
    watched = tmp_path / "Downloads"
    watched.mkdir()
    (watched / "note.txt").write_text("hello", encoding="utf-8")

    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "watched_paths": [str(watched)],
                "destination_root": str(tmp_path / "Organized"),
                "ollama_model": "phi3",
                "ollama_url": "http://127.0.0.1:11434/api/generate",
                "auto_organize_safe_moves": True,
                "db_path": str(tmp_path / "osagent.db"),
                "thresholds": {
                    "stale_days": 30,
                    "large_file_mb": 10,
                    "disk_warn_percent": 95,
                },
                "ignored_paths": [],
            }
        ),
        encoding="utf-8",
    )

    exit_code = main(["--config", str(config_path), "--json", "scan", str(watched)])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == 0
    assert payload["total_files"] == 1
    assert "Scan complete" in captured.err


def test_cli_scan_can_disable_progress(tmp_path: Path, capsys) -> None:
    watched = tmp_path / "Downloads"
    watched.mkdir()
    (watched / "note.txt").write_text("hello", encoding="utf-8")

    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "watched_paths": [str(watched)],
                "destination_root": str(tmp_path / "Organized"),
                "ollama_model": "phi3",
                "ollama_url": "http://127.0.0.1:11434/api/generate",
                "auto_organize_safe_moves": True,
                "db_path": str(tmp_path / "osagent.db"),
                "thresholds": {
                    "stale_days": 30,
                    "large_file_mb": 10,
                    "disk_warn_percent": 95,
                },
                "ignored_paths": [],
            }
        ),
        encoding="utf-8",
    )

    exit_code = main(["--config", str(config_path), "--no-progress", "--json", "scan", str(watched)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.err == ""


def test_cli_scan_summary_is_human_friendly(tmp_path: Path, capsys) -> None:
    watched = tmp_path / "Downloads"
    watched.mkdir()
    (watched / "note.txt").write_text("hello", encoding="utf-8")

    config_path = tmp_path / "config.json"
    config_path.write_text(
        json.dumps(
            {
                "watched_paths": [str(watched)],
                "destination_root": str(tmp_path / "Organized"),
                "ollama_model": "phi3",
                "ollama_url": "http://127.0.0.1:11434/api/generate",
                "auto_organize_safe_moves": True,
                "db_path": str(tmp_path / "osagent.db"),
                "thresholds": {"stale_days": 30, "large_file_mb": 10, "disk_warn_percent": 95, "cpu_pause_percent": 95, "memory_pause_percent": 95, "duplicate_candidate_min_size_kb": 64},
                "ignored_paths": [],
                "worker_count": 4,
                "ollama_worker_count": 1,
                "snapshot_interval_seconds": 300,
                "throttle_sleep_seconds": 0.01
            }
        ),
        encoding="utf-8",
    )
    exit_code = main(["--config", str(config_path), "scan", str(watched)])
    captured = capsys.readouterr()

    assert exit_code == 0
    assert "Scanned:" in captured.out
    assert "Category Breakdown" in captured.out


def test_cli_config_set_and_get_string(tmp_path: Path, capsys) -> None:
    config_path = tmp_path / "config.json"

    exit_code = main(["--config", str(config_path), "config", "set", "destination_root", "D:\\Organized"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert exit_code == 0
    assert payload["value"] == "D:\\Organized"

    exit_code = main(["--config", str(config_path), "config", "get", "destination_root"])
    captured = capsys.readouterr()
    value = json.loads(captured.out)
    assert exit_code == 0
    assert value == "D:\\Organized"


def test_cli_config_set_list_value(tmp_path: Path, capsys) -> None:
    config_path = tmp_path / "config.json"

    exit_code = main(["--config", str(config_path), "config", "set", "watched_paths", "[\"D:/Downloads\", \"E:/Inbox\"]"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == 0
    assert payload["value"] == ["D:/Downloads", "E:/Inbox"]


def test_cli_daemon_status_when_not_running(tmp_path: Path, capsys) -> None:
    config_path = tmp_path / "config.json"

    exit_code = main(["--config", str(config_path), "daemon", "status"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == 0
    assert payload["running"] is False


def test_cli_doctor_json(tmp_path: Path, capsys) -> None:
    config_path = tmp_path / "config.json"

    exit_code = main(["--config", str(config_path), "--json", "doctor"])
    captured = capsys.readouterr()
    payload = json.loads(captured.out)

    assert exit_code == 0
    assert "checks" in payload
    assert "config" in payload
