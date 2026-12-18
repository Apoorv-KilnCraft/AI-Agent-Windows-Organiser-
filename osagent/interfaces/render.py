from __future__ import annotations

from pathlib import Path


RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
CYAN = "\033[36m"
GREEN = "\033[32m"
YELLOW = "\033[33m"
BLUE = "\033[34m"
MAGENTA = "\033[35m"
RED = "\033[31m"

ASCII_BANNER = r"""
   ____   _____   ___    _____  ______ _   _  _____
  / __ \ / ____| / _ \  / ____||  ____| \ | ||_   _|
 | |  | | (___  | | | || |  __ | |__  |  \| |  | |
 | |  | |\___ \ | | | || | |_ ||  __| | . ` |  | |
 | |__| |____) || |_| || |__| || |____| |\  | _| |_
  \____/|_____/  \___/  \_____||______|_| \_||_____|
"""


def _format_bytes(num: int) -> str:
    value = float(num)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if value < 1024 or unit == "TB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{num} B"


def _style(text: str, *styles: str) -> str:
    return "".join(styles) + text + RESET


def _title(label: str) -> str:
    line = "=" * 78
    banner = "\n".join(_style(row, BOLD, MAGENTA) for row in ASCII_BANNER.strip("\n").splitlines())
    return f"{banner}\n{_style(line, DIM)}\n{_style('OSAGENT // ' + label, BOLD, CYAN)}\n{_style(line, DIM)}"


def _section(label: str) -> str:
    return _style(f"[ {label} ]", BOLD, BLUE)


def _bullet(label: str, value: str, color: str = GREEN) -> str:
    return f"  {_style(label + ':', BOLD, color)} {value}"


def _shorten(path: str, max_len: int = 92) -> str:
    if len(path) <= max_len:
        return path
    return "..." + path[-(max_len - 3):]


def render_scan_summary(summary: dict[str, object]) -> str:
    lines = [
        _title("Scan Summary"),
        _bullet("Scanned", str(summary["scanned_path"])),
        _bullet("Files", str(summary["total_files"])),
        _bullet("Total Size", _format_bytes(int(summary["total_bytes"]))),
        "",
        _section("Category Breakdown"),
    ]
    for category, count in dict(summary["category_counts"]).items():
        lines.append(f"  - {category:<12} {count}")
    samples = list(summary["sample_files"])
    if samples:
        lines.extend(["", _section("Largest Samples")])
        for index, sample in enumerate(samples[:10], start=1):
            lines.append(f"  {index:>2}. {_shorten(sample)}")
    return "\n".join(lines)


def render_action_summary(summary: dict[str, object], results: list[dict[str, object]] | None = None) -> str:
    lines = [
        _title("Organize Plan"),
        _bullet("Planned Actions", str(summary["total_actions"])),
    ]
    if results is not None:
        lines.append(_bullet("Executed", str(len(results))))
    lines.extend(["", _section("Category Breakdown")])
    for category, count in dict(summary["category_counts"]).items():
        lines.append(f"  - {category:<12} {count}")
    lines.extend(["", _section("Review Sample")])
    for item in list(summary["review_items"])[:12]:
        target = _shorten(str(item["target"]))
        destination = _shorten(str(item["destination"] or "-"))
        confidence = f"{float(item['confidence']) * 100:.0f}%"
        lines.append(f"  - {_style(Path(target).name, BOLD)}")
        lines.append(f"    from: {target}")
        lines.append(f"    to:   {destination}")
        lines.append(f"    meta: confidence {confidence} | approval={item['requires_approval']}")
    return "\n".join(lines)


def render_stats_summary(summary: dict[str, object]) -> str:
    current = dict(summary["current"])
    averages = dict(summary["historical_average"])
    pressure = str(current["pressure_level"])
    pressure_color = RED if pressure == "high" else YELLOW if pressure == "elevated" else GREEN
    lines = [
        _title("System Health"),
        _bullet("CPU", f"{current['cpu_percent']}%"),
        _bullet("Memory", f"{current['memory_percent']}%"),
        _bullet("Disk", f"{current['disk_percent']}%"),
        _bullet("Pressure", pressure, pressure_color),
        "",
        _section("Historical Average"),
        f"  - CPU      {averages['cpu_percent']}%",
        f"  - Memory   {averages['memory_percent']}%",
        f"  - Disk     {averages['disk_percent']}%",
        "",
        _section("Cleanup Signals"),
        f"  - Temp usage        {_format_bytes(int(summary['temp_dir_size_bytes']))}",
        f"  - Duplicate groups  {summary['duplicate_groups']}",
        f"  - Duplicate bytes   {_format_bytes(int(summary['duplicate_bytes']))}",
    ]
    if summary["large_files"]:
        lines.extend(["", _section("Large Files")])
        for path in list(summary["large_files"])[:8]:
            lines.append(f"  - {_shorten(path)}")
    if summary["stale_files"]:
        lines.extend(["", _section("Stale Files")])
        for path in list(summary["stale_files"])[:8]:
            lines.append(f"  - {_shorten(path)}")
    if summary.get("top_processes"):
        lines.extend(["", _section("Top Processes")])
        for process in list(summary["top_processes"])[:8]:
            lines.append(
                f"  - {process['name']} (pid {process['pid']}) | RAM {process['memory_mb']} MB | CPU {process['cpu_percent']}%"
            )
    return "\n".join(lines)


def render_suggest_summary(summary: dict[str, object]) -> str:
    lines = [
        _title("Suggestions"),
        _bullet("Suggested Actions", str(summary["total_actions"])),
        "",
        _section("Top Actions"),
    ]
    for item in list(summary["top_actions"])[:12]:
        approval = _style("approval", BOLD, YELLOW) if item["requires_approval"] else _style("safe", BOLD, GREEN)
        lines.append(f"  - {_style(str(item['action']), BOLD, MAGENTA)} | confidence {item['confidence']} | {approval}")
        lines.append(f"    target: {_shorten(str(item['target']))}")
        lines.append(f"    reason: {item['reason']}")
    return "\n".join(lines)


def render_duplicates_summary(duplicates: dict[str, list[str]]) -> str:
    lines = [
        _title("Duplicate Report"),
        _bullet("Duplicate Groups", str(len(duplicates))),
    ]
    if duplicates:
        lines.extend(["", _section("Sample Groups")])
    for digest, paths in list(duplicates.items())[:12]:
        lines.append(f"  - {_style(digest[:12] + '...', BOLD)} | {len(paths)} files")
        for path in paths[:3]:
            lines.append(f"    {_shorten(path)}")
    return "\n".join(lines)


def render_restore_report(report: dict[str, object]) -> str:
    lines = [
        _title("Restore Report"),
        _bullet("Recent Moves", str(report["total_moves"])),
    ]
    if report["restore_examples"]:
        lines.extend(["", _section("Recent Restore Targets")])
    for item in list(report["restore_examples"])[:12]:
        lines.append(f"  - {_style(str(item['action_id']), BOLD)}")
        lines.append(f"    current: {_shorten(str(item['current_location']))}")
        lines.append(f"    restore: {_shorten(str(item['restore_to']))}")
        lines.append(f"    time:    {item['created_at']}")
    return "\n".join(lines)


def render_doctor_report(report: dict[str, object]) -> str:
    lines = [
        _title("Doctor"),
        _bullet("Overall", "healthy" if report["ok"] else "issues found", GREEN if report["ok"] else YELLOW),
        "",
        _section("Checks"),
    ]
    for check in list(report["checks"]):
        status = _style("OK", BOLD, GREEN) if check["ok"] else _style("WARN", BOLD, YELLOW)
        lines.append(f"  - {status} {check['name']}: {check['message']}")
    lines.extend(["", _section("Runtime Config")])
    for key, value in dict(report["config"]).items():
        lines.append(f"  - {key}: {value}")
    return "\n".join(lines)
