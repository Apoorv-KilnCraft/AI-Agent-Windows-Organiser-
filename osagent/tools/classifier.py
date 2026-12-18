from __future__ import annotations

from pathlib import Path


EXTENSION_MAP = {
    "images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".heic", ".ico", ".tif", ".tiff", ".raw"},
    "videos": {".mp4", ".mkv", ".avi", ".mov", ".webm", ".wmv", ".flv", ".m4v", ".mpeg", ".mpg", ".3gp"},
    "documents": {
        ".pdf", ".doc", ".docx", ".txt", ".rtf", ".ppt", ".pptx", ".xls", ".xlsx", ".csv",
        ".odt", ".ods", ".odp", ".epub", ".log", ".pages", ".numbers", ".key", ".tsv"
    },
    "archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".cab"},
    "code": {
        ".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".c", ".cpp", ".cs", ".go", ".rs", ".html", ".css", ".json",
        ".yaml", ".yml", ".toml", ".md", ".xml", ".ini", ".cfg", ".conf", ".sh", ".ps1", ".sql", ".php", ".rb",
        ".swift", ".kt", ".dart", ".vue", ".svelte", ".env", ".gitignore", ".dockerfile"
    },
    "apps": {".exe", ".msi", ".lnk", ".bat", ".cmd", ".appx", ".msix", ".scr"},
    "audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"},
}


def classify_by_extension(path: str) -> str | None:
    path_obj = Path(path)
    suffix = path_obj.suffix.lower()
    filename = path_obj.name.lower()
    for category, extensions in EXTENSION_MAP.items():
        if suffix in extensions or filename in extensions:
            return category
    if filename.startswith("screenshot") or filename.startswith("img_"):
        return "images"
    if filename.endswith(".tar.gz"):
        return "archives"
    return None
