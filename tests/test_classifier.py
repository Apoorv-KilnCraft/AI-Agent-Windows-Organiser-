from osagent.tools.classifier import classify_by_extension


def test_classify_by_extension_known_types() -> None:
    assert classify_by_extension("photo.jpg") == "images"
    assert classify_by_extension("movie.mp4") == "videos"
    assert classify_by_extension("notes.pdf") == "documents"
    assert classify_by_extension("archive.zip") == "archives"
    assert classify_by_extension("script.py") == "code"


def test_classify_by_extension_unknown_type() -> None:
    assert classify_by_extension("blob.unknown") is None


def test_classify_by_extension_expanded_types() -> None:
    assert classify_by_extension("track.mp3") == "audio"
    assert classify_by_extension("settings.ini") == "code"
    assert classify_by_extension("backup.iso") == "archives"
    assert classify_by_extension("Screenshot 2026-03-19.png") == "images"
