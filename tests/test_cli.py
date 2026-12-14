from __future__ import annotations

import io
import json
import runpy
import sys
from pathlib import Path

import pytest

from inboxsort import __version__
from inboxsort.cli import console_safe, main
from tests.fakes import FakeTransport, anthropic_reply, openai_reply

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"
MAIL = EXAMPLES / "mail"
LABELS = EXAMPLES / "labels.json"
KEY = "sk-test-0123456789"
VERDICT = json.dumps(
    {"category": "important", "priority": "high", "reply": "Combinado, obrigado."}
)


def _run(
    argv: list[str], env: dict[str, str] | None = None, transport: FakeTransport | None = None
) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    code = main(argv, environ=env or {}, transport=transport, stdout=out, stderr=err)
    return code, out.getvalue(), err.getvalue()


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main(["--version"])
    assert __version__ in capsys.readouterr().out


def test_demo_offline_with_accuracy(tmp_path: Path) -> None:
    code, out, err = _run([str(MAIL), "--labels", str(LABELS), "--out", str(tmp_path)])
    assert (code, err) == (0, "")
    assert "01-fatura-internet.eml" in out
    assert "inbox.mbox#3" in out
    assert "Category accuracy:" in out
    out.encode("ascii")
    for name in ("report.md", "report.html", "results.json"):
        assert (tmp_path / name).stat().st_size > 0
    data = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert data["evaluation"]["labelled"] == 19
    assert data["evaluation"]["category_accuracy"] >= 0.8


def test_reports_hold_no_body_and_no_address(tmp_path: Path) -> None:
    _run([str(MAIL), "--replies", "--out", str(tmp_path)])
    for name in ("report.md", "report.html", "results.json"):
        text = (tmp_path / name).read_text(encoding="utf-8")
        for secret in (
            "carla@empresa.example.com",
            "voce@example.org",
            "Precisamos fechar o escopo",
            "482913",
            "golpe.example.net/login",
        ):
            assert secret not in text, (name, secret)


def test_phishing_example_is_flagged(tmp_path: Path) -> None:
    _run([str(MAIL / "15-phishing.eml"), "--out", str(tmp_path)])
    flags = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))["results"][0][
        "flags"
    ]
    assert {"display-name-spoof", "risky-attachment", "prompt-injection"} <= set(flags)


def test_min_accuracy_fails_the_run(tmp_path: Path) -> None:
    code, out, _ = _run(
        [str(MAIL), "--labels", str(LABELS), "--min-accuracy", "1.01", "--out", str(tmp_path)]
    )
    assert code == 2
    code, out, _ = _run(
        [str(MAIL), "--labels", str(LABELS), "--min-accuracy", "0.99", "--out", str(tmp_path)]
    )
    assert code == 1
    assert "below 99.0%" in out
    code, out, _ = _run(
        [str(MAIL), "--labels", str(LABELS), "--min-accuracy", "0.9", "--out", str(tmp_path)]
    )
    assert code == 0


def test_min_accuracy_needs_labels(tmp_path: Path) -> None:
    code, _, err = _run([str(MAIL), "--min-accuracy", "0.5", "--out", str(tmp_path)])
    assert code == 2
    assert "--labels" in err


def test_labels_for_unknown_messages_fail_before_any_llm_call(tmp_path: Path) -> None:
    labels = tmp_path / "labels.json"
    labels.write_text('{"ghost.eml": {"category": "other", "priority": "low"}}')
    wire = FakeTransport(anthropic_reply(VERDICT))
    code, _, err = _run(
        [str(MAIL), "--labels", str(labels), "--llm", "anthropic", "--out", str(tmp_path / "o")],
        {"ANTHROPIC_API_KEY": KEY},
        wire,
    )
    assert code == 2
    assert "not in this run" in err
    assert wire.calls == []


def test_bad_out_directory_fails_before_any_llm_call(tmp_path: Path) -> None:
    blocker = tmp_path / "file"
    blocker.write_text("x")
    wire = FakeTransport(anthropic_reply(VERDICT))
    code, _, err = _run(
        [str(MAIL), "--llm", "anthropic", "--out", str(blocker / "sub")],
        {"ANTHROPIC_API_KEY": KEY},
        wire,
    )
    assert code == 2
    assert "report directory" in err
    assert wire.calls == []


def test_llm_run_uses_the_key_and_never_prints_it(tmp_path: Path) -> None:
    replies = [anthropic_reply(VERDICT) for _ in range(19)]
    wire = FakeTransport(*replies)
    code, out, err = _run(
        [str(MAIL), "--llm", "anthropic", "--replies", "--out", str(tmp_path)],
        {"ANTHROPIC_API_KEY": KEY},
        wire,
    )
    assert code == 0
    assert len(wire.calls) == 19
    assert wire.calls[0][1]["x-api-key"] == KEY
    assert "llm calls: 19" in out
    blobs = [out, err] + [p.read_text(encoding="utf-8") for p in tmp_path.iterdir()]
    assert all(KEY not in blob for blob in blobs)
    data = json.loads((tmp_path / "results.json").read_text(encoding="utf-8"))
    assert data["results"][0]["reply"] == "Combinado, obrigado."


def test_max_calls_caps_the_llm(tmp_path: Path) -> None:
    wire = FakeTransport(anthropic_reply(VERDICT), anthropic_reply(VERDICT))
    code, out, _ = _run(
        [str(MAIL), "--llm", "anthropic", "--max-calls", "2", "--out", str(tmp_path)],
        {"ANTHROPIC_API_KEY": KEY},
        wire,
    )
    assert code == 0
    assert len(wire.calls) == 2
    assert "llm calls: 2" in out


@pytest.mark.parametrize("bad", ["sk-x\n", "sk x", "", "é" * 3, "k" * 513])
def test_malformed_key_is_refused_without_echo(tmp_path: Path, bad: str) -> None:
    wire = FakeTransport()
    code, out, err = _run(
        [str(MAIL), "--llm", "anthropic", "--out", str(tmp_path)], {"ANTHROPIC_API_KEY": bad}, wire
    )
    assert code == 2
    assert wire.calls == []
    if bad.strip():
        assert bad.strip() not in out + err


def test_anthropic_without_a_key(tmp_path: Path) -> None:
    code, _, err = _run([str(MAIL), "--llm", "anthropic", "--out", str(tmp_path)])
    assert code == 2
    assert "ANTHROPIC_API_KEY" in err


def test_key_goes_to_a_custom_endpoint_only_when_trusted(tmp_path: Path) -> None:
    argv = [
        str(MAIL / "13-oi.eml"),
        "--llm",
        "openai",
        "--model",
        "m",
        "--base-url",
        "https://llm.example.com/v1",
        "--out",
        str(tmp_path),
    ]
    env = {"OPENAI_API_KEY": KEY}
    wire = FakeTransport(openai_reply(VERDICT))
    code, _, err = _run(argv, env, wire)
    assert code == 2
    assert "--trust-endpoint" in err
    assert wire.calls == []
    code, _, _ = _run([*argv, "--trust-endpoint"], env, wire)
    assert code == 0
    assert wire.calls[0][0] == "https://llm.example.com/v1/chat/completions"


def test_local_openai_compatible_server_needs_no_key(tmp_path: Path) -> None:
    wire = FakeTransport(openai_reply(VERDICT))
    code, _, _ = _run(
        [
            str(MAIL / "13-oi.eml"),
            "--llm",
            "openai",
            "--model",
            "llama",
            "--base-url",
            "http://localhost:11434/v1",
            "--out",
            str(tmp_path),
        ],
        {},
        wire,
    )
    assert code == 0
    assert wire.calls[0][1] == {}


@pytest.mark.parametrize(
    ("tail", "message"),
    [
        (["--llm", "openai"], "--model"),
        (["--llm", "openai", "--model", "m", "--base-url", "http://llm.example.com"], "base URL"),
        (["--max-calls", "0"], "--max-calls"),
        (["--max-messages", "0"], "--max-messages"),
        (["--labels", "nope.json"], "cannot read"),
    ],
)
def test_input_errors_exit_2(tmp_path: Path, tail: list[str], message: str) -> None:
    code, _, err = _run([str(MAIL), "--out", str(tmp_path), *tail])
    assert code == 2
    assert message in err


def test_missing_mail_path(tmp_path: Path) -> None:
    code, _, err = _run([str(tmp_path / "nope.eml"), "--out", str(tmp_path)])
    assert code == 2
    assert "nope.eml" in err


def test_max_messages(tmp_path: Path) -> None:
    code, _, err = _run([str(MAIL), "--max-messages", "3", "--out", str(tmp_path)])
    assert code == 2
    assert "more than 3" in err


def test_console_safe_strips_terminal_escapes() -> None:
    assert console_safe("a\x1b[2Jb\né.eml") == "a?[2Jb?\\xe9.eml"


def test_python_dash_m_runs_the_cli(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["inboxsort", "--version"])
    with pytest.raises(SystemExit) as stop:
        runpy.run_module("inboxsort", run_name="__main__")
    assert stop.value.code == 0


def test_one_hostile_message_does_not_stop_the_run(tmp_path: Path) -> None:
    box = tmp_path / "box"
    box.mkdir()
    (box / "good.eml").write_bytes((MAIL / "13-oi.eml").read_bytes())
    (box / "evil.eml").write_bytes(b"From: a@example.com\r\nSubject: =?utf-8?b?a?=\r\n\r\nhi\r\n")
    code, out, _ = _run([str(box), "--out", str(tmp_path / "out")])
    assert code == 0
    assert "evil.eml" in out
    assert "good.eml" in out


def test_message_ids_are_redacted_in_reports_and_console(tmp_path: Path) -> None:
    box = tmp_path / "joao.silva@example.com"
    box.mkdir()
    (box / "Re_ exame - maria.souza@example.org 11998765432.eml").write_bytes(
        (MAIL / "13-oi.eml").read_bytes()
    )
    out_dir = tmp_path / "out"
    code, out, _ = _run([str(tmp_path), "--out", str(out_dir)])
    assert code == 0
    assert "[email]/Re_ exame - [email] [number].eml" in out
    blobs = [out] + [p.read_text(encoding="utf-8") for p in out_dir.iterdir()]
    for blob in blobs:
        for secret in ("joao.silva", "maria.souza", "11998765432"):
            assert secret not in blob


def test_a_report_that_cannot_be_written_is_a_usage_error(tmp_path: Path) -> None:
    out_dir = tmp_path / "private-folder" / "out"
    (out_dir / "report.md").mkdir(parents=True)
    code, _, err = _run([str(MAIL / "13-oi.eml"), "--out", str(out_dir)])
    assert code == 2
    assert "cannot write report.md" in err
    assert "private-folder" not in err
