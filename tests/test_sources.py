from __future__ import annotations

import sys
import tracemalloc
from pathlib import Path

import pytest

from inboxsort import sources
from inboxsort.limits import Limits
from inboxsort.sources import SourceError, iter_sources
from tests.mail import raw


def _ids(paths: list[Path], limits: Limits | None = None) -> list[str]:
    return [message_id for message_id, _ in iter_sources(paths, limits or Limits())]


def test_eml_file(tmp_path: Path) -> None:
    path = tmp_path / "a.eml"
    path.write_bytes(raw(subject="one"))
    assert list(iter_sources([path], Limits())) == [("a.eml", raw(subject="one"))]


def test_directory_is_walked_sorted_and_relative(tmp_path: Path) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "b.eml").write_bytes(raw())
    (tmp_path / "sub" / "a.eml").write_bytes(raw())
    (tmp_path / "notes.txt").write_text("not mail")
    assert _ids([tmp_path]) == ["b.eml", "sub/a.eml"]


def _mbox(*bodies: str) -> bytes:
    out = b""
    for body in bodies:
        out += b"From sender@example.com Mon Dec 14 10:00:00 2026\n"
        out += raw(body=body).replace(b"\r\n", b"\n") + b"\n"
    return out


def test_mbox_is_split_and_from_lines_unescaped(tmp_path: Path) -> None:
    path = tmp_path / "box.mbox"
    path.write_bytes(_mbox("first", ">From the start\nsecond", "third"))
    items = list(iter_sources([path], Limits()))
    assert [message_id for message_id, _ in items] == ["box.mbox#1", "box.mbox#2", "box.mbox#3"]
    assert b"\nFrom the start" in items[1][1]
    assert b"From sender@example.com" not in items[0][1]


def test_file_starting_with_from_line_is_an_mbox_whatever_its_name(tmp_path: Path) -> None:
    path = tmp_path / "Inbox"
    path.write_bytes(_mbox("a", "b"))
    assert _ids([path]) == ["Inbox#1", "Inbox#2"]


def test_message_bigger_than_the_limit_is_cut_at_limit_plus_one(tmp_path: Path) -> None:
    (tmp_path / "big.eml").write_bytes(raw(body="x" * 5000))
    (tmp_path / "box.mbox").write_bytes(_mbox("y" * 5000, "small"))
    limits = Limits(max_message_bytes=1000)
    items = list(iter_sources([tmp_path], limits))
    assert [len(data) for _, data in items][:2] == [1001, 1001]
    assert b"small" in items[2][1]


def test_too_many_messages_is_an_error(tmp_path: Path) -> None:
    for n in range(3):
        (tmp_path / f"{n}.eml").write_bytes(raw())
    with pytest.raises(SourceError, match="more than 2 messages"):
        _ids([tmp_path], Limits(max_messages=2))


def test_missing_path_is_an_error_that_names_only_the_file(tmp_path: Path) -> None:
    with pytest.raises(SourceError) as error:
        _ids([tmp_path / "private" / "nope.eml"])
    assert "nope.eml" in str(error.value)
    assert "private" not in str(error.value)


def test_mbox_over_the_file_limit_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "box.mbox"
    path.write_bytes(_mbox("a" * 500))
    with pytest.raises(SourceError, match="larger than"):
        _ids([path], Limits(max_mbox_bytes=100))


def test_symlinks_are_skipped(tmp_path: Path) -> None:
    target = tmp_path / "outside.eml"
    target.write_bytes(raw())
    folder = tmp_path / "box"
    folder.mkdir()
    try:
        (folder / "link.eml").symlink_to(target)
    except OSError:
        pytest.skip("symlinks need privileges on this system")
    assert _ids([folder]) == []


def test_empty_mbox_yields_nothing(tmp_path: Path) -> None:
    path = tmp_path / "e.mbox"
    path.write_bytes(b"")
    assert _ids([path]) == []


def test_lines_before_the_first_from_line_are_dropped(tmp_path: Path) -> None:
    path = tmp_path / "x.mbox"
    path.write_bytes(b"junk\n" + _mbox("only"))
    assert _ids([path]) == ["x.mbox#1"]


def test_a_huge_mbox_message_is_not_held_in_memory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    held: list[int] = []
    original = sources._finish

    def spy(lines: list[bytes], cap: int) -> bytes:
        held.append(sum(len(line) for line in lines))
        return original(lines, cap)

    monkeypatch.setattr(sources, "_finish", spy)
    path = tmp_path / "box.mbox"
    path.write_bytes(_mbox("\n".join(["z" * 50] * 2000)))
    list(iter_sources([path], Limits(max_message_bytes=1000)))
    assert held
    assert held[0] < 1100


def test_symlinks_are_skipped_whatever_the_platform(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "link.eml").write_bytes(raw())
    (tmp_path / "real.eml").write_bytes(raw())
    monkeypatch.setattr(Path, "is_symlink", lambda self: self.name == "link.eml")
    assert _ids([tmp_path]) == ["real.eml"]


def test_a_giant_single_line_is_read_in_bounded_chunks(tmp_path: Path) -> None:
    path = tmp_path / "line.mbox"
    with path.open("wb") as stream:
        stream.write(b"From a@example.com Mon Dec 14 10:00:00 2026\nSubject: x\n\n")
        stream.write(b"A" * (20 * 1024 * 1024) + b"\n")
    tracemalloc.start()
    items = list(iter_sources([path], Limits(max_message_bytes=1024 * 1024)))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert len(items[0][1]) == 1024 * 1024 + 1
    assert peak < 5 * 1024 * 1024


def test_from_inside_a_long_line_is_not_a_separator(tmp_path: Path) -> None:
    path = tmp_path / "x.mbox"
    long_line = b"B" * (200 * 1024) + b"From not-a-separator\n"
    path.write_bytes(_mbox("one") + b"From a@example.com Mon\n\n" + long_line)
    assert _ids([path]) == ["x.mbox#1", "x.mbox#2"]


def test_junctions_and_linked_folders_are_not_entered(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    inbox = tmp_path / "inbox"
    (inbox / "link").mkdir(parents=True)
    (inbox / "link" / "outside.eml").write_bytes(raw())
    (inbox / "mine.eml").write_bytes(raw())
    monkeypatch.setattr(Path, "is_junction", lambda self: self.name == "link")
    assert _ids([inbox]) == ["mine.eml"]


@pytest.mark.skipif(sys.platform != "win32", reason="junctions are a Windows feature")
def test_a_real_windows_junction_is_not_entered(tmp_path: Path) -> None:
    import _winapi  # type: ignore[import-not-found,unused-ignore]  # noqa: PLC0415

    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.eml").write_bytes(raw())
    inbox = tmp_path / "inbox"
    inbox.mkdir()
    (inbox / "mine.eml").write_bytes(raw())
    _winapi.CreateJunction(str(outside), str(inbox / "link"))  # type: ignore[attr-defined,unused-ignore]
    assert _ids([inbox]) == ["mine.eml"]
