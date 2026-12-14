"""Reads messages from .eml files, mbox files and folders of them. Read-only, no network.

A message is read up to `max_message_bytes + 1` bytes, so the parser sees it was cut.
Symlinks are skipped, so a folder cannot point the run at files outside it.
Errors name the file only, never its folder (a path may hold a person's name).
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import BinaryIO

from inboxsort.limits import Limits

_FROM = b"From "


class SourceError(ValueError):
    """A path cannot be read as mail."""


def iter_sources(paths: Sequence[Path], limits: Limits) -> Iterator[tuple[str, bytes]]:
    count = 0
    for path in paths:
        for item in _one(path, limits):
            count += 1
            if count > limits.max_messages:
                raise SourceError(f"more than {limits.max_messages} messages; use --max-messages")
            yield item


def _one(path: Path, limits: Limits) -> Iterator[tuple[str, bytes]]:
    if path.is_dir():
        for child in sorted(path.rglob("*")):
            if child.is_symlink() or not child.is_file():
                continue
            if child.suffix.lower() in (".eml", ".mbox"):
                yield from _file(child, child.relative_to(path).as_posix(), limits)
        return
    yield from _file(path, path.name, limits)


def _file(path: Path, name: str, limits: Limits) -> Iterator[tuple[str, bytes]]:
    try:
        size = path.stat().st_size
        with path.open("rb") as stream:
            head = stream.read(len(_FROM))
            stream.seek(0)
            if path.suffix.lower() == ".mbox" or head == _FROM:
                if size > limits.max_mbox_bytes:
                    raise SourceError(f"{path.name} is larger than {limits.max_mbox_bytes} bytes")
                yield from _mbox(stream, name, limits.max_message_bytes + 1)
            else:
                yield name, stream.read(limits.max_message_bytes + 1)
    except OSError as error:
        raise SourceError(f"cannot read {path.name}") from error


def _mbox(stream: BinaryIO, name: str, cap: int) -> Iterator[tuple[str, bytes]]:
    number = 0
    current: list[bytes] | None = None
    size = 0
    for line in stream:
        if line.startswith(_FROM):
            if current is not None:
                number += 1
                yield f"{name}#{number}", _finish(current, cap)
            current, size = [], 0
            continue
        if current is None or size > cap:
            continue
        kept = line[1:] if line.startswith(b">") and line.lstrip(b">").startswith(_FROM) else line
        current.append(kept)
        size += len(kept)
    if current is not None:
        number += 1
        yield f"{name}#{number}", _finish(current, cap)


def _finish(lines: list[bytes], cap: int) -> bytes:
    return b"".join(lines)[:cap]
