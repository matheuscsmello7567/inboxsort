"""Report renderers: Markdown, a static HTML page and JSON.

Subjects, ids and replies are untrusted text. HTML escapes everything with html.escape and
the page carries a Content-Security-Policy that allows no script, no image and no link
target; Markdown escapes the characters that make links, emphasis, tables or raw HTML, and
defuses the autolinks and @mentions that GitHub creates even from escaped text.
The report never holds a message body or a sender address. Output is deterministic.
"""

from __future__ import annotations

import base64
import hashlib
import html
import json
import re
from collections import Counter
from dataclasses import asdict, dataclass

from inboxsort.evaluate import Evaluation
from inboxsort.models import Category, Result

STYLE = (
    "body{font:15px/1.5 system-ui,sans-serif;max-width:64rem;margin:2rem auto;padding:0 1rem}"
    "table{border-collapse:collapse;width:100%;margin:1rem 0}"
    "th,td{border:1px solid #ccc;padding:.3rem .5rem;text-align:left;vertical-align:top}"
    ".high{color:#a1121c;font-weight:600}.flag{color:#8a5a00}"
)
_STYLE_HASH = base64.b64encode(hashlib.sha256(STYLE.encode()).digest()).decode()
CSP = f"default-src 'none'; style-src 'sha256-{_STYLE_HASH}'; base-uri 'none'; form-action 'none'"
_MD_SPECIAL = re.compile(r"([\\`*_\[\]()#!|~<>&])")  # & stops entities such as &commat;
_ZWSP = "\u200b"
_AUTOLINK = re.compile(r"(?i)(@|#(?=\w)|:(?=[/\w])|\bwww\.)")


@dataclass(frozen=True)
class Report:
    results: list[Result]
    evaluation: Evaluation | None = None


def _summary(report: Report) -> dict[str, int]:
    counts = Counter(r.classification.category.value for r in report.results)
    return {c.value: counts[c.value] for c in Category if counts[c.value]}


def _md(text: str) -> str:
    flat = " ".join(text.split())
    flat = _AUTOLINK.sub(lambda match: match.group(0) + _ZWSP, flat)
    return _MD_SPECIAL.sub(r"\\\1", flat)


def _pct(value: float) -> str:
    return f"{100 * value:.1f}%"


class MarkdownRenderer:
    filename = "report.md"

    def render(self, report: Report) -> str:
        lines = ["# inboxsort report", ""]
        lines += [f"- **{name}**: {count}" for name, count in _summary(report).items()]
        lines += ["", "| Message | Category | Priority | Source | Flags | Subject |"]
        lines.append("|---|---|---|---|---|---|")
        for r in report.results:
            c = r.classification
            lines.append(
                f"| {_md(r.shown_id)} | {c.category} | {c.priority} | {c.source} | "
                f"{_md(', '.join(c.flags))} | {_md(r.subject)} |"
            )
        replies = [r for r in report.results if r.classification.reply]
        if replies:
            lines += ["", "## Suggested replies (never sent)", ""]
            for r in replies:
                lines.append(f"- **{_md(r.shown_id)}**: {_md(r.classification.reply or '')}")
        if report.evaluation is not None:
            lines += ["", *_md_evaluation(report.evaluation)]
        return "\n".join(lines) + "\n"


def _md_evaluation(ev: Evaluation) -> list[str]:
    lines = [
        "## Accuracy",
        "",
        f"Labelled messages: {ev.labelled} (unlabelled: {ev.unlabelled})",
        "",
        f"- Category accuracy: **{_pct(ev.category_accuracy)}**",
        f"- Priority accuracy: **{_pct(ev.priority_accuracy)}**",
        "",
        "| Category | Precision | Recall | F1 | Support |",
        "|---|---|---|---|---|",
    ]
    lines += [
        f"| {m.category} | {_pct(m.precision)} | {_pct(m.recall)} | {_pct(m.f1)} | {m.support} |"
        for m in ev.per_category
    ]
    names = list(ev.confusion)
    lines += ["", "Confusion matrix (rows: label, columns: prediction)", ""]
    lines.append("| label \\\\ predicted | " + " | ".join(names) + " |")
    lines.append("|---|" + "---|" * len(names))
    lines += [
        f"| {truth} | " + " | ".join(str(row[n]) for n in names) + " |"
        for truth, row in ev.confusion.items()
    ]
    return lines


def _e(text: str) -> str:
    return html.escape(text, quote=True)


class HtmlRenderer:
    filename = "report.html"

    def render(self, report: Report) -> str:
        head = (
            '<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n'
            f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
            '<meta name="referrer" content="no-referrer">\n'
            f"<title>inboxsort report</title>\n<style>{STYLE}</style>\n</head>\n"
        )
        parts = ["<body>", "<h1>inboxsort report</h1>", "<ul>"]
        parts += [f"<li>{_e(n)}: {count}</li>" for n, count in _summary(report).items()]
        parts.append("</ul>")
        parts.append(
            "<table><tr><th>Message</th><th>Category</th><th>Priority</th><th>Source</th>"
            "<th>Flags</th><th>Subject</th><th>Suggested reply (never sent)</th></tr>"
        )
        for r in report.results:
            c = r.classification
            parts.append(
                f"<tr><td>{_e(r.shown_id)}</td><td>{_e(c.category)}</td>"
                f'<td class="{_e(c.priority)}">{_e(c.priority)}</td><td>{_e(c.source)}</td>'
                f'<td class="flag">{_e(", ".join(c.flags))}</td><td>{_e(r.subject)}</td>'
                f"<td>{_e(c.reply or '')}</td></tr>"
            )
        parts.append("</table>")
        if report.evaluation is not None:
            parts += _html_evaluation(report.evaluation)
        parts.append("</body>\n</html>")
        return head + "\n".join(parts) + "\n"


def _html_evaluation(ev: Evaluation) -> list[str]:
    parts = [
        "<h2>Accuracy</h2>",
        f"<p>Labelled messages: {ev.labelled} (unlabelled: {ev.unlabelled})</p>",
        f"<p>Category accuracy: <strong>{_pct(ev.category_accuracy)}</strong> · "
        f"Priority accuracy: <strong>{_pct(ev.priority_accuracy)}</strong></p>",
        "<table><tr><th>Category</th><th>Precision</th><th>Recall</th><th>F1</th>"
        "<th>Support</th></tr>",
    ]
    parts += [
        f"<tr><td>{_e(m.category)}</td><td>{_pct(m.precision)}</td><td>{_pct(m.recall)}</td>"
        f"<td>{_pct(m.f1)}</td><td>{m.support}</td></tr>"
        for m in ev.per_category
    ]
    parts.append("</table>")
    names = list(ev.confusion)
    parts.append("<table><tr><th>label \\ predicted</th>")
    parts[-1] += "".join(f"<th>{_e(n)}</th>" for n in names) + "</tr>"
    for truth, row in ev.confusion.items():
        cells = "".join(f"<td>{row[n]}</td>" for n in names)
        parts.append(f"<tr><th>{_e(truth)}</th>{cells}</tr>")
    parts.append("</table>")
    return parts


class JsonRenderer:
    filename = "results.json"

    def render(self, report: Report) -> str:
        results = [
            {
                "id": r.shown_id,
                "subject": r.subject,
                "category": r.classification.category.value,
                "priority": r.classification.priority.value,
                "source": r.classification.source,
                "reasons": list(r.classification.reasons),
                "flags": list(r.classification.flags),
                "reply": r.classification.reply,
            }
            for r in report.results
        ]
        evaluation = None if report.evaluation is None else asdict(report.evaluation)
        data = {"results": results, "summary": _summary(report), "evaluation": evaluation}
        return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False, default=str) + "\n"
