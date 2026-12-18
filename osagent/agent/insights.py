from __future__ import annotations

from collections import Counter

from osagent.models import FileRecord, PlannedAction, ScanSummary, SystemSnapshot


def build_scan_summary(scanned_path: str, records: list[FileRecord]) -> ScanSummary:
    counts = Counter(record.category or "unknown" for record in records)
    sample_files = [record.path for record in sorted(records, key=lambda item: item.size, reverse=True)[:10]]
    return ScanSummary(
        scanned_path=scanned_path,
        total_files=len(records),
        total_bytes=sum(record.size for record in records),
        category_counts=dict(sorted(counts.items())),
        sample_files=sample_files,
    )


def summarize_actions(actions: list[PlannedAction]) -> dict[str, object]:
    by_category = Counter()
    by_reason = Counter()
    review_items: list[dict[str, object]] = []
    for action in actions:
        category = action.destination.split("\\")[-2].lower() if action.destination and "\\" in action.destination else action.action
        by_category[category] += 1
        by_reason[action.reason] += 1
        if len(review_items) < 12:
            review_items.append(
                {
                    "target": action.target,
                    "destination": action.destination,
                    "reason": action.reason,
                    "confidence": round(action.confidence, 2),
                    "requires_approval": action.requires_approval,
                }
            )
    return {
        "total_actions": len(actions),
        "category_counts": dict(sorted(by_category.items())),
        "top_reasons": dict(by_reason.most_common(5)),
        "review_items": review_items,
    }


def summarize_snapshot(snapshot: SystemSnapshot, history: list[dict[str, object]]) -> dict[str, object]:
    averages = {
        "cpu_percent": round(sum(float(item["cpu_percent"]) for item in history) / len(history), 2) if history else snapshot.cpu_percent,
        "memory_percent": round(sum(float(item["memory_percent"]) for item in history) / len(history), 2) if history else snapshot.memory_percent,
        "disk_percent": round(sum(float(item["disk_percent"]) for item in history) / len(history), 2) if history else snapshot.disk_percent,
    }
    return {
        "current": {
            "cpu_percent": snapshot.cpu_percent,
            "memory_percent": snapshot.memory_percent,
            "disk_percent": snapshot.disk_percent,
            "pressure_level": snapshot.pressure_level,
        },
        "historical_average": averages,
        "large_files": snapshot.large_files[:10],
        "stale_files": snapshot.stale_files[:10],
        "duplicate_groups": snapshot.duplicate_groups,
        "duplicate_bytes": snapshot.duplicate_bytes,
        "temp_dir_size_bytes": snapshot.temp_dir_size_bytes,
        "top_processes": [
            {
                "pid": process.pid,
                "name": process.name,
                "cpu_percent": process.cpu_percent,
                "memory_mb": process.memory_mb,
                "status": process.status,
            }
            for process in snapshot.top_processes[:8]
        ],
    }
