"""A small, Qt-free download history kept beside the settings file."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List


class HistoryStore:
    """Newest-first list of finished downloads, capped so the file stays small."""

    MAX_ITEMS = 200

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        self._items: List[Dict[str, Any]] = []
        self.load()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> None:
        try:
            if self._path.is_file():
                with open(self._path, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, list):
                    self._items = [item for item in data if isinstance(item, dict)]
        except (OSError, ValueError):
            self._items = []

    def save(self) -> None:
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self._path.with_suffix(".json.tmp")
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self._items[: self.MAX_ITEMS], fh, indent=2, ensure_ascii=False)
            os.replace(tmp, self._path)
        except OSError:
            pass

    def add(self, title: str, path: str, size: int | None, meta: str) -> Dict[str, Any]:
        entry = {
            "title": title or "Untitled",
            "path": path or "",
            "size": int(size or 0),
            "meta": meta,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "when": datetime.now().strftime("%b %d, %Y · %I:%M %p"),
        }
        self._items.insert(0, entry)
        del self._items[self.MAX_ITEMS:]
        self.save()
        return entry

    def items(self) -> List[Dict[str, Any]]:
        return list(self._items)

    def clear(self) -> None:
        self._items = []
        self.save()

    def search(self, query: str) -> List[Dict[str, Any]]:
        text = (query or "").strip().lower()
        if not text:
            return self.items()
        return [
            item for item in self._items
            if text in str(item.get("title", "")).lower()
            or text in str(item.get("meta", "")).lower()
        ]
