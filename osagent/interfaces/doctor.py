from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

from osagent.config import AgentConfig
from osagent.interfaces.daemon import daemon_status
from osagent.interfaces.notify import ToastNotifier


def run_doctor(config: AgentConfig, config_path: Path) -> dict[str, object]:
    checks: list[dict[str, object]] = []

    checks.append(
        {
            "name": "config_file",
            "ok": config_path.exists(),
            "message": str(config_path.resolve()),
        }
    )
    checks.append(
        {
            "name": "destination_root",
            "ok": Path(config.destination_root).exists(),
            "message": config.destination_root,
        }
    )
    for watched in config.watched_paths:
        checks.append(
            {
                "name": f"watched_path:{watched}",
                "ok": Path(watched).exists(),
                "message": watched,
            }
        )
    checks.append(
        {
            "name": "database_parent",
            "ok": Path(config.db_path).parent.exists(),
            "message": str(Path(config.db_path).parent),
        }
    )

    ollama_ok, ollama_message = _check_ollama(config)
    checks.append({"name": "ollama", "ok": ollama_ok, "message": ollama_message})

    checks.append(
        {
            "name": "notifications",
            "ok": ToastNotifier is not None,
            "message": "win10toast-click available" if ToastNotifier is not None else "notification backend unavailable",
        }
    )
    daemon = daemon_status(config_path)
    checks.append(
        {
            "name": "daemon",
            "ok": bool(daemon.get("running", False)),
            "message": json.dumps(daemon),
        }
    )

    return {
        "ok": all(bool(check["ok"]) or str(check["name"]).startswith("daemon") for check in checks),
        "checks": checks,
        "config": {
            "ollama_model": config.ollama_model,
            "ollama_url": config.ollama_url,
            "notifications_enabled": config.notifications_enabled,
            "daemon_poll_seconds": config.daemon_poll_seconds,
        },
    }


def _check_ollama(config: AgentConfig) -> tuple[bool, str]:
    tags_url = config.ollama_url.replace("/api/generate", "/api/tags")
    try:
        with urllib.request.urlopen(tags_url, timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except (OSError, urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        return False, f"unreachable: {exc}"

    model_names = {str(item.get("name")) for item in payload.get("models", [])}
    if config.ollama_model in model_names or any(name.startswith(config.ollama_model + ":") for name in model_names):
        return True, f"reachable; model '{config.ollama_model}' available"
    return False, f"reachable; model '{config.ollama_model}' not found"
