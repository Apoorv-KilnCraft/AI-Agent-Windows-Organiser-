from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from osagent.agent.service import AgentService
from osagent.config import (
    default_config_path,
    ensure_config,
    expand_path,
    get_config_value,
    load_config_payload,
    parse_config_value,
    save_config_payload,
    set_config_value,
)
from osagent.interfaces.render import (
    render_action_summary,
    render_doctor_report,
    render_duplicates_summary,
    render_restore_report,
    render_scan_summary,
    render_stats_summary,
    render_suggest_summary,
)
from osagent.interfaces.daemon import daemon_run, daemon_start, daemon_status, daemon_stop
from osagent.interfaces.doctor import run_doctor
from osagent.interfaces.watcher import run_watcher
from osagent.memory.store import MemoryStore
from osagent.progress import ProgressReporter


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="osagent",
        description="Local AI-powered OS assistant",
        epilog=(
            "Examples:\n"
            "  osagent --help\n"
            "  osagent init\n"
            "  osagent config show\n"
            "  osagent config set watched_paths \"[\\\"D:/Downloads\\\"]\"\n"
            "  osagent scan\n"
            "  osagent organize --dry-run\n"
            "  osagent suggest\n"
            "  osagent restore-report\n\n"
            "For subcommand help:\n"
            "  osagent <subcommand> --help"
        ),
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument("--config", default=str(default_config_path()), help="Path to config JSON")
    parser.add_argument("--no-progress", action="store_true", help="Disable CLI progress output")
    parser.add_argument("--json", action="store_true", help="Print full JSON output instead of summary view")
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("init", help="Create a default config and print next steps")
    subparsers.add_parser("doctor", help="Run environment and configuration diagnostics")

    config_parser = subparsers.add_parser(
        "config",
        help="Show or edit config values",
        description="Inspect or update config values without editing JSON by hand.",
    )
    config_subparsers = config_parser.add_subparsers(dest="config_command", required=True)
    config_subparsers.add_parser("show", help="Show the full config")
    config_get = config_subparsers.add_parser("get", help="Get a config value")
    config_get.add_argument("key")
    config_set = config_subparsers.add_parser("set", help="Set a config value")
    config_set.add_argument("key")
    config_set.add_argument("value")

    scan = subparsers.add_parser(
        "scan",
        help="Inspect files and print metadata",
        description="Scan a path and show a review-friendly summary. Use --json for structured output.",
    )
    scan.add_argument("path", nargs="?", default=None)

    organize = subparsers.add_parser(
        "organize",
        help="Classify and move files",
        description="Plan or apply safe file organization actions.",
    )
    organize.add_argument("path", nargs="?", default=None)
    mode = organize.add_mutually_exclusive_group()
    mode.add_argument("--apply", action="store_true")
    mode.add_argument("--dry-run", action="store_true")

    watch = subparsers.add_parser(
        "watch",
        help="Start background watcher",
        description="Watch configured folders and auto-organize safe file moves.",
    )
    watch.add_argument("--once", action="store_true", help="Organize watched paths once and exit")

    stats = subparsers.add_parser(
        "stats",
        help="Show system stats",
        description="Show current system health, cleanup signals, and recent trends.",
    )
    stats.add_argument("path", nargs="?", default=None)

    duplicates = subparsers.add_parser(
        "duplicates",
        help="Find duplicate files",
        description="Find duplicate files using staged grouping and hashing.",
    )
    duplicates.add_argument("path", nargs="?", default=None)

    suggest = subparsers.add_parser(
        "suggest",
        help="Generate cleanup suggestions",
        description="Generate ranked cleanup and review suggestions.",
    )
    suggest.add_argument("path", nargs="?", default=None)

    approve = subparsers.add_parser(
        "approve",
        help="Approve and execute an action",
        description="Approve a previously proposed action and optionally execute it.",
    )
    approve.add_argument("action_id")
    approve.add_argument("--approve-only", action="store_true")

    reject = subparsers.add_parser(
        "reject",
        help="Reject a proposed action",
        description="Reject a proposed action so OsAgent can learn from feedback.",
    )
    reject.add_argument("action_id")

    ignore = subparsers.add_parser(
        "ignore",
        help="Ignore a path in future scans",
        description="Ignore a file or folder in future scans.",
    )
    ignore.add_argument("target")

    restore_report = subparsers.add_parser(
        "restore-report",
        help="Show recently moved files and how to restore them",
        description="Show recent move history and restore targets.",
    )
    restore_report.add_argument("--limit", type=int, default=20)

    restore = subparsers.add_parser(
        "restore",
        help="Restore moved files to their original locations",
        description="Restore one or more moved files back to their original locations.",
    )
    restore.add_argument("--action-id", default=None)
    restore.add_argument("--last", type=int, default=None)
    restore.add_argument("--dry-run", action="store_true")

    close = subparsers.add_parser(
        "close",
        help="Close a process by pid",
        description="Terminate a process by pid. Prefer review/approval suggestions first.",
    )
    close.add_argument("pid", type=int)
    close.add_argument("--dry-run", action="store_true")

    daemon_parser = subparsers.add_parser(
        "daemon",
        help="Run background monitoring and notifications",
        description="Manage the OsAgent background daemon.",
    )
    daemon_subparsers = daemon_parser.add_subparsers(dest="daemon_command", required=True)
    daemon_subparsers.add_parser("start", help="Start the background daemon")
    daemon_subparsers.add_parser("stop", help="Stop the background daemon")
    daemon_subparsers.add_parser("status", help="Show daemon status")
    daemon_subparsers.add_parser("run", help=argparse.SUPPRESS, description=argparse.SUPPRESS)

    return parser


def _service_from_args(args: argparse.Namespace) -> tuple[AgentService, MemoryStore]:
    config = ensure_config(Path(args.config))
    config.watched_paths = [str(expand_path(path)) for path in config.watched_paths]
    config.destination_root = str(expand_path(config.destination_root))
    store = MemoryStore(config.db_path)
    return AgentService(config, store), store


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    progress = ProgressReporter(enabled=not args.no_progress)
    quiet_progress = progress.phase_callback()
    if args.command == "init":
        config_path = Path(args.config)
        config = ensure_config(config_path)
        print(json.dumps({
            "message": "Config ready",
            "config_path": str(config_path.resolve()),
            "watched_paths": config.watched_paths,
            "destination_root": config.destination_root,
            "next_steps": [
                f"osagent --config \"{config_path}\" scan",
                f"osagent --config \"{config_path}\" organize --dry-run",
                f"osagent --config \"{config_path}\" watch",
            ],
        }, indent=2))
        return 0
    if args.command == "config":
        config_path = Path(args.config)
        payload = load_config_payload(config_path)
        if args.config_command == "show":
            print(json.dumps(payload, indent=2))
        elif args.config_command == "get":
            print(json.dumps(get_config_value(payload, args.key), indent=2))
        elif args.config_command == "set":
            value = parse_config_value(args.value)
            updated = set_config_value(payload, args.key, value)
            save_config_payload(updated, config_path)
            print(json.dumps({
                "message": "Config updated",
                "key": args.key,
                "value": get_config_value(updated, args.key),
                "config_path": str(config_path.resolve()),
            }, indent=2))
        return 0
    if args.command == "doctor":
        config_path = Path(args.config)
        config = ensure_config(config_path)
        report = run_doctor(config, config_path)
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print(render_doctor_report(report))
        return 0
    if args.command == "daemon":
        config_path = Path(args.config)
        if args.daemon_command == "start":
            print(json.dumps(daemon_start(config_path), indent=2))
        elif args.daemon_command == "stop":
            print(json.dumps(daemon_stop(config_path), indent=2))
        elif args.daemon_command == "status":
            print(json.dumps(daemon_status(config_path), indent=2))
        elif args.daemon_command == "run":
            service, store = _service_from_args(args)
            try:
                daemon_run(service, store, config_path)
            finally:
                store.close()
            return 0
        return 0

    service, store = _service_from_args(args)
    try:
        if args.command == "scan":
            summary = service.scan_summary(args.path, progress_callback=progress.emit)
            progress.finish(f"Scan complete | {summary.total_files} files")
            if args.json:
                print(json.dumps(asdict(summary), indent=2))
            else:
                print(render_scan_summary(asdict(summary)))
        elif args.command == "organize":
            apply = bool(args.apply)
            summary, results = service.organize_summary(args.path, apply=apply and not args.dry_run, progress_callback=progress.emit)
            progress.finish(f"Organize complete | {summary['total_actions']} planned | {len(results)} executed")
            if args.json:
                print(json.dumps({
                    "summary": summary,
                    "execution_results": [asdict(result) for result in results],
                }, indent=2))
            else:
                print(render_action_summary(summary, [asdict(result) for result in results]))
        elif args.command == "watch":
            if args.once:
                all_actions = []
                all_results = []
                for path in service.config.watched_paths:
                    summary, results = service.organize_summary(path, apply=True, progress_callback=progress.emit)
                    all_actions.append(summary)
                    all_results.extend(results)
                progress.finish(f"Watch-once complete | {sum(int(item['total_actions']) for item in all_actions)} planned | {len(all_results)} executed")
                payload = {
                    "summaries": all_actions,
                    "execution_results": [asdict(result) for result in all_results],
                }
                if args.json:
                    print(json.dumps(payload, indent=2))
                else:
                    print(render_action_summary(all_actions[0], [asdict(result) for result in all_results]) if all_actions else "No actions")
            else:
                run_watcher(service)
        elif args.command == "stats":
            summary = service.stats_summary(args.path, progress_callback=quiet_progress)
            progress.finish("Stats complete")
            if args.json:
                print(json.dumps(summary, indent=2))
            else:
                print(render_stats_summary(summary))
        elif args.command == "duplicates":
            duplicates = service.duplicates(args.path, progress_callback=progress.emit)
            progress.finish(f"Duplicate scan complete | {len(duplicates)} groups")
            if args.json:
                print(json.dumps(duplicates, indent=2))
            else:
                print(render_duplicates_summary(duplicates))
        elif args.command == "suggest":
            summary = service.suggest_summary(args.path, progress_callback=quiet_progress)
            progress.finish(f"Suggest complete | {summary['total_actions']} actions")
            if args.json:
                print(json.dumps(summary, indent=2))
            else:
                print(render_suggest_summary(summary))
        elif args.command == "approve":
            print(json.dumps(asdict(service.approve(args.action_id, execute=not args.approve_only)), indent=2))
        elif args.command == "reject":
            print(json.dumps(asdict(service.reject(args.action_id)), indent=2))
        elif args.command == "ignore":
            print(json.dumps(asdict(service.ignore(args.target)), indent=2))
        elif args.command == "restore-report":
            report = service.restore_report(limit=args.limit)
            if args.json:
                print(json.dumps(report, indent=2))
            else:
                print(render_restore_report(report))
        elif args.command == "restore":
            results = service.restore(action_id=args.action_id, last=args.last, dry_run=args.dry_run)
            print(json.dumps([asdict(result) for result in results], indent=2))
        elif args.command == "close":
            print(json.dumps(asdict(service.close_process(args.pid, dry_run=args.dry_run)), indent=2))
        return 0
    finally:
        store.close()


if __name__ == "__main__":
    raise SystemExit(main())
