from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import hashlib
import mimetypes
import os
import shutil
from pathlib import Path

from osagent.models import ExecutionResult, FileRecord
from osagent.progress import ProgressUpdate


def scan_directory(
    path: str,
    ignored_paths: set[str] | None = None,
    progress_callback=None,
    worker_count: int = 8,
    cache_lookup=None,
    cache_store=None,
    cache_purge=None,
) -> list[FileRecord]:
    ignored = ignored_paths or set()
    file_paths: list[str] = []
    for root, dirs, filenames in os.walk(path):
        dirs[:] = [d for d in dirs if str(Path(root, d).resolve()) not in ignored]
        for filename in filenames:
            full_path = str(Path(root, filename).resolve())
            if full_path in ignored:
                continue
            file_paths.append(full_path)

    def _build_record(full_path: str) -> FileRecord | None:
        try:
            stat = os.stat(full_path)
        except OSError:
            return None
        if cache_lookup is not None:
            cached = cache_lookup(
                full_path,
                size=stat.st_size,
                modified_time=stat.st_mtime,
                accessed_time=stat.st_atime,
                created_time=stat.st_ctime,
            )
            if cached is not None:
                return cached
        mime_type, _ = mimetypes.guess_type(full_path)
        record = FileRecord(
            path=full_path,
            name=Path(full_path).name,
            extension=Path(full_path).suffix.lower(),
            size=stat.st_size,
            modified_time=stat.st_mtime,
            accessed_time=stat.st_atime,
            created_time=stat.st_ctime,
            mime_type=mime_type,
        )
        if cache_store is not None:
            cache_store(record)
        return record

    total = len(file_paths)
    records: list[FileRecord] = []
    if total == 0:
        if progress_callback is not None:
            progress_callback(ProgressUpdate(phase="Scanning", current=0, total=0, message="no files found"))
        return records

    with ThreadPoolExecutor(max_workers=max(1, worker_count)) as executor:
        for processed, record in enumerate(executor.map(_build_record, file_paths), start=1):
            if record is not None:
                records.append(record)
            if progress_callback is not None and (processed == 1 or processed % 50 == 0 or processed == total):
                progress_callback(
                    ProgressUpdate(
                        phase="Scanning",
                        current=processed,
                        total=total,
                        message=f"last file: {Path(file_paths[processed - 1]).name}",
                    )
                )
    if cache_purge is not None:
        cache_purge(file_paths)
    return records


def file_hash(path: str, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def group_duplicates(paths: list[str], progress_callback=None, worker_count: int = 8) -> dict[str, list[str]]:
    by_size: dict[int, list[str]] = {}
    total_paths = len(paths)
    def _path_size(path: str) -> tuple[str, int | None]:
        try:
            return path, os.path.getsize(path)
        except OSError:
            return path, None

    if total_paths:
        with ThreadPoolExecutor(max_workers=max(1, worker_count)) as executor:
            for index, (path, size) in enumerate(executor.map(_path_size, paths), start=1):
                if size is not None:
                    by_size.setdefault(size, []).append(path)
                if progress_callback is not None and (index == 1 or index % 50 == 0 or index == total_paths):
                    progress_callback(
                        ProgressUpdate(
                            phase="Grouping",
                            current=index,
                            total=total_paths,
                            message=f"sized: {Path(path).name}",
                        )
                    )

    duplicates: dict[str, list[str]] = {}
    candidate_groups = [same_size_paths for same_size_paths in by_size.values() if len(same_size_paths) >= 2]
    total_candidates = sum(len(group) for group in candidate_groups)
    candidate_paths = [path for group in candidate_groups for path in group]

    def _hash_path(path: str) -> tuple[str, str | None]:
        try:
            return path, file_hash(path)
        except OSError:
            return path, None

    hash_groups: dict[str, list[str]] = {}
    if candidate_paths:
        with ThreadPoolExecutor(max_workers=max(1, worker_count)) as executor:
            for hashed, (path, digest) in enumerate(executor.map(_hash_path, candidate_paths), start=1):
                if digest is not None:
                    hash_groups.setdefault(digest, []).append(path)
                if progress_callback is not None and (hashed == 1 or hashed % 25 == 0 or hashed == total_candidates):
                    progress_callback(
                        ProgressUpdate(
                            phase="Hashing",
                            current=hashed,
                            total=max(total_candidates, 1),
                            message=f"hashed: {Path(path).name}",
                        )
                    )

    for digest, grouped in hash_groups.items():
        if len(grouped) > 1:
            duplicates[digest] = grouped
    if progress_callback is not None:
        progress_callback(ProgressUpdate(phase="Duplicates", current=len(duplicates), message="duplicate scan complete"))
    return duplicates


def safe_destination(destination_root: str, category: str, relative_path: str) -> str:
    destination = Path(destination_root) / category.capitalize() / relative_path
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not destination.exists():
        return str(destination.resolve())

    stem = destination.stem
    suffix = destination.suffix
    counter = 1
    while True:
        candidate = destination.parent / f"{stem}_{counter}{suffix}"
        if not candidate.exists():
            return str(candidate.resolve())
        counter += 1


def move_file(file_path: str, destination_path: str) -> ExecutionResult:
    shutil.move(file_path, destination_path)
    return ExecutionResult(
        action_id="",
        action="move_file",
        target=file_path,
        destination=destination_path,
        success=True,
        message=f"Moved to {destination_path}",
    )


def is_path_within(path: str, roots: list[str]) -> bool:
    candidate = Path(path).resolve()
    resolved_roots = [Path(root).resolve() for root in roots]
    return any(root == candidate or root in candidate.parents for root in resolved_roots)
