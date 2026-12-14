from __future__ import annotations

import json
from pathlib import Path

import pytest

from inboxsort.evaluate import Label, evaluate
from inboxsort.models import Category, Classification, Priority, Result
from inboxsort.render import HtmlRenderer, JsonRenderer, MarkdownRenderer, Report
from inboxsort.store import DirectoryStore

HOSTILE = "<script>alert(1)</script> [x](https://evil.example.net) @team #1 www.example.org |"


def _report(with_eval: bool = True) -> Report:
    results = [
        Result(
            "a<b>.eml",
            HOSTILE,
            Classification(
                Category.BILLING,
                Priority.HIGH,
                "rules",
                reasons=("billing:fatura",),
                flags=("prompt-injection",),
                reply=HOSTILE,
            ),
        ),
        Result("c.eml", "ok", Classification(Category.OTHER, Priority.NORMAL, "rules")),
    ]
    labels = {"c.eml": Label(Category.OTHER, Priority.NORMAL)}
    return Report(results, evaluate(results, labels) if with_eval else None)


def test_html_is_escaped_and_locked_down() -> None:
    page = HtmlRenderer().render(_report())
    assert "<script>" not in page
    assert "&lt;script&gt;" in page
    assert "a&lt;b&gt;.eml" in page
    assert "Content-Security-Policy" in page
    assert "default-src 'none'" in page
    assert "<a " not in page


def test_markdown_defuses_links_mentions_and_tables() -> None:
    text = MarkdownRenderer().render(_report())
    assert "<script>" not in text
    assert "](https" not in text
    assert "@team" not in text
    assert "@\u200bteam" in text
    assert "www.\u200b" in text
    assert "\\|" in text
    assert "Category accuracy" in text


def test_json_is_sorted_and_carries_metrics() -> None:
    data = json.loads(JsonRenderer().render(_report()))
    assert data["results"][0]["category"] == "billing"
    assert data["results"][0]["subject"] == HOSTILE
    assert data["evaluation"]["labelled"] == 1
    assert data["summary"] == {"billing": 1, "other": 1}


def test_reports_without_evaluation() -> None:
    report = _report(with_eval=False)
    assert "accuracy" not in MarkdownRenderer().render(report)
    assert "accuracy" not in HtmlRenderer().render(report)
    assert json.loads(JsonRenderer().render(report))["evaluation"] is None


def test_directory_store_writes_inside_only(tmp_path: Path) -> None:
    store = DirectoryStore(tmp_path)
    store.save("report.md", "x")
    assert (tmp_path / "report.md").read_text(encoding="utf-8") == "x"
    for name in ("../evil.md", "sub/evil.md", "..\\evil.md", ""):
        with pytest.raises(ValueError, match="plain file name"):
            store.save(name, "x")


def test_markdown_escapes_html_entities() -> None:
    subject = "cc &commat;octocat see owner/repo&num;1 javascript&colon;alert"
    report = Report([Result("a.eml", subject, Classification(Category.OTHER, Priority.LOW, "r"))])
    text = MarkdownRenderer().render(report)
    assert "\\&commat;" in text
    assert "\\&num;" in text
    assert " &commat;" not in text
