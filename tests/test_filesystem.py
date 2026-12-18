from __future__ import annotations

from pathlib import Path

from osagent.tools.filesystem import group_duplicates, is_path_within, safe_destination


def test_group_duplicates(tmp_path: Path) -> None:
    a = tmp_path / "a.txt"
    b = tmp_path / "b.txt"
    c = tmp_path / "c.txt"
    a.write_text("same", encoding="utf-8")
    b.write_text("same", encoding="utf-8")
    c.write_text("different", encoding="utf-8")

    duplicates = group_duplicates([str(a), str(b), str(c)])

    assert len(duplicates) == 1
    assert sorted(next(iter(duplicates.values()))) == sorted([str(a), str(b)])


def test_is_path_within(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    child = root / "file.txt"
    child.write_text("x", encoding="utf-8")
    outside = tmp_path / "outside.txt"
    outside.write_text("x", encoding="utf-8")

    assert is_path_within(str(child), [str(root)])
    assert not is_path_within(str(outside), [str(root)])


def test_safe_destination_avoids_collision(tmp_path: Path) -> None:
    destination_root = tmp_path / "Organized"
    first = safe_destination(str(destination_root), "images", "photo.jpg")
    Path(first).write_text("x", encoding="utf-8")
    second = safe_destination(str(destination_root), "images", "photo.jpg")

    assert second != first
    assert second.endswith("photo_1.jpg")
