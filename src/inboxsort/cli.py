"""Command line and composition root: the one place that picks the real adapters.

Exit codes: 0 done, 1 accuracy below --min-accuracy, 2 bad input.
Console output is ASCII and carries ids, labels and flags only: never a subject, a body or
an address. The API key comes from the environment and is printed nowhere.
Every input is checked before the first LLM call, so a typo cannot waste paid calls.
"""

from __future__ import annotations

import argparse
import os
import re
import sys
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from typing import TextIO

from inboxsort import __version__
from inboxsort.evaluate import Evaluation, LabelsError, evaluate, load_labels
from inboxsort.limits import DEFAULT_LIMITS
from inboxsort.llm import LlmClassifier, LlmSettings
from inboxsort.ports import Classifier, LlmProvider, Transport
from inboxsort.providers.anthropic import AnthropicProvider
from inboxsort.providers.http import UrllibTransport
from inboxsort.providers.openai_compat import OpenAICompatProvider
from inboxsort.render import HtmlRenderer, JsonRenderer, MarkdownRenderer, Report
from inboxsort.rules import RulesClassifier
from inboxsort.service import sort_messages
from inboxsort.sources import SourceError, iter_sources
from inboxsort.store import DirectoryStore

KEY_ENV = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
_KEY = re.compile(r"[\x21-\x7e]{1,512}")
_UNPRINTABLE = re.compile(r"[\x00-\x1f\x7f]")


class UsageError(Exception):
    """Bad input: reported on stderr, exit code 2."""


def console_safe(text: str) -> str:
    """ASCII without control characters: a file name cannot drive the terminal."""
    return _UNPRINTABLE.sub("?", text).encode("ascii", "backslashreplace").decode("ascii")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="inboxsort",
        description="Sort e-mail files (.eml, mbox, folders) by category and priority.",
    )
    parser.add_argument("--version", action="version", version=f"inboxsort {__version__}")
    parser.add_argument("paths", nargs="+", type=Path, help=".eml files, mbox files or folders")
    parser.add_argument("--out", type=Path, default=Path("report"), help="report directory")
    parser.add_argument("--labels", type=Path, help="JSON labels: measure the accuracy")
    parser.add_argument("--min-accuracy", type=float, help="exit 1 below this (0 to 1)")
    parser.add_argument("--replies", action="store_true", help="suggest replies (never sent)")
    parser.add_argument("--llm", choices=sorted(KEY_ENV), help="classify with an LLM")
    parser.add_argument("--model", help="LLM model name")
    parser.add_argument("--base-url", help="LLM endpoint (https; http only for localhost)")
    parser.add_argument(
        "--trust-endpoint",
        action="store_true",
        help="allow sending the API key to a custom --base-url",
    )
    parser.add_argument("--max-calls", type=int, default=200, help="LLM call budget")
    parser.add_argument("--max-messages", type=int, default=DEFAULT_LIMITS.max_messages)
    return parser


def main(
    argv: Sequence[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    transport: Transport | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    out = stdout or sys.stdout
    err = stderr or sys.stderr
    args = _parser().parse_args(argv)
    try:
        report, llm_calls = _run(args, os.environ if environ is None else environ, transport)
    except (UsageError, SourceError, LabelsError) as error:
        print(f"inboxsort: error: {console_safe(str(error))}", file=err)
        return 2
    store = DirectoryStore(args.out)
    for renderer in (MarkdownRenderer(), HtmlRenderer(), JsonRenderer()):
        try:
            store.save(renderer.filename, renderer.render(report))
        except OSError:  # the OSError would print the full path
            print(f"inboxsort: error: cannot write {renderer.filename}", file=err)
            return 2
    return _summary(report, args, llm_calls, out)


def _run(
    args: argparse.Namespace, environ: Mapping[str, str], transport: Transport | None
) -> tuple[Report, int]:
    if args.min_accuracy is not None:
        if not 0 <= args.min_accuracy <= 1:
            raise UsageError("--min-accuracy must be between 0 and 1")
        if args.labels is None:
            raise UsageError("--min-accuracy needs --labels")
    if not 1 <= args.max_calls <= 100_000:
        raise UsageError("--max-calls must be between 1 and 100000")
    if not 1 <= args.max_messages <= 1_000_000:
        raise UsageError("--max-messages must be between 1 and 1000000")
    limits = replace(DEFAULT_LIMITS, max_messages=args.max_messages)
    labels = load_labels(args.labels) if args.labels is not None else None
    ids = [message_id for message_id, _ in iter_sources(args.paths, limits)]
    if labels is not None:
        # A label naming no message of this run raises here, before any paid call.
        evaluate([], {k: v for k, v in labels.items() if k not in ids})
    try:
        args.out.mkdir(parents=True, exist_ok=True)
    except OSError as error:
        raise UsageError(f"cannot create the report directory {args.out.name}") from error
    classifier: Classifier = RulesClassifier()
    llm: LlmClassifier | None = None
    if args.llm is not None:
        llm = LlmClassifier(
            _provider(args, environ, transport),
            RulesClassifier(),
            args.max_calls,
            replies=args.replies,
        )
        classifier = llm
    results = sort_messages(
        iter_sources(args.paths, limits), classifier, limits, replies=args.replies
    )
    evaluation = evaluate(results, labels) if labels is not None else None
    return Report(results, evaluation), (llm.calls if llm else 0)


def _provider(
    args: argparse.Namespace, environ: Mapping[str, str], transport: Transport | None
) -> LlmProvider:
    try:
        settings = LlmSettings.for_provider(args.llm, model=args.model, base_url=args.base_url)
    except ValueError as error:
        raise UsageError(str(error)) from None
    name = KEY_ENV[args.llm]
    key = environ.get(name)
    if key is not None and not _KEY.fullmatch(key):
        # A stray newline would reach http.client, whose error quotes the value.
        raise UsageError(f"{name} must be 1 to 512 printable ASCII characters, no spaces")
    if key is not None and settings.custom_endpoint and not args.trust_endpoint:
        raise UsageError(f"{name} would go to a custom --base-url; pass --trust-endpoint")
    wire = transport or UrllibTransport()
    if settings.provider == "anthropic":
        if key is None:
            raise UsageError(f"set the {name} environment variable")
        return AnthropicProvider(settings, key, wire)
    return OpenAICompatProvider(settings, key, wire)


def _summary(report: Report, args: argparse.Namespace, llm_calls: int, out: TextIO) -> int:
    for result in report.results:
        c = result.classification
        flags = f"  [{', '.join(c.flags)}]" if c.flags else ""
        print(
            console_safe(
                f"{result.shown_id:<28} {c.category:<12} {c.priority:<6} {c.source}{flags}"
            ),
            file=out,
        )
    print(
        f"{len(report.results)} messages, llm calls: {llm_calls}. "
        f"Report: {console_safe(str(args.out / 'report.html'))}",
        file=out,
    )
    if report.evaluation is None:
        return 0
    return _accuracy(report.evaluation, args.min_accuracy, out)


def _accuracy(ev: Evaluation, minimum: float | None, out: TextIO) -> int:
    print(
        f"Category accuracy: {100 * ev.category_accuracy:.1f}% "
        f"({ev.labelled} labelled), priority accuracy: {100 * ev.priority_accuracy:.1f}%",
        file=out,
    )
    if minimum is not None and ev.category_accuracy < minimum:
        print(f"Category accuracy is below {100 * minimum:.1f}%.", file=out)
        return 1
    return 0
