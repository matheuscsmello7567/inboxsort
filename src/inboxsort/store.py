"""Writes report files into one directory, never outside it."""

from __future__ import annotations

import re
from pathlib import Path

_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}")


class DirectoryStore:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def save(self, name: str, text: str) -> None:
        if not _NAME.fullmatch(name):
            raise ValueError("a report name must be a plain file name")
        (self._directory / name).write_text(text, encoding="utf-8", newline="\n")
