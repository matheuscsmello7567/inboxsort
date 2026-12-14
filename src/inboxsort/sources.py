"""Reads messages from .eml files, mbox files and folders of them. Read-only, no network.

A message is read up to `max_message_bytes + 1` bytes, so the parser sees it was cut.
Symlinks are skipped, so a folder cannot point the run at files outside it.
Errors name the file only, never its folder (a path may hold a person's name).
"""

from __future__ import annotations

import os
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import BinaryIO

from inboxsort.limits import Limits

_FROM = b"From "
_CHUNK = 64 * 1024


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
        # os.walk without followlinks, and junctions pruned by hand: rglob enters a
        # Windows junction, which is not a symlink.
        for root, folders, files in os.walk(path, followlinks=False):
            here = Path(root)
            folders[:] = sorted(f for f in folders if not _is_link(here / f))
            for name in sorted(files):
                child = here / name
                if child.suffix.lower() in (".eml", ".mbox") and not _is_link(child):
                    yield from _file(child, child.relative_to(path).as_posix(), limits)
        return
    yield from _file(path, path.name, limits)


def _is_link(path: Path) -> bool:
    return path.is_symlink() or path.is_junction()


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
    """Splits on "From " lines. Reads at most _CHUNK bytes at a time, so a giant line
    never sits in memory whole; only a chunk at the start of a line can be a separator."""
    number = 0
    current: list[bytes] | None = None
    size = 0
    at_line_start = True
    while chunk := stream.readline(_CHUNK):
        starts_line, at_line_start = at_line_start, chunk.endswith(b"\n")
        if starts_line and chunk.startswith(_FROM):
            if current is not None:
                number += 1
                yield f"{name}#{number}", _finish(current, cap)
            current, size = [], 0
            continue
        if current is None or size > cap:
            continue
        if starts_line and chunk.startswith(b">") and chunk.lstrip(b">").startswith(_FROM):
            chunk = chunk[1:]
        current.append(chunk)
        size += len(chunk)
    if current is not None:
        number += 1
        yield f"{name}#{number}", _finish(current, cap)


def _finish(chunks: list[bytes], cap: int) -> bytes:
    return b"".join(chunks)[:cap]
