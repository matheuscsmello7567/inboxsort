"""Measures the classifier against hand-made labels: accuracy, per-category precision, recall
and F1, and a confusion matrix (true category -> predicted category -> count).

An undefined ratio (no prediction or no example of a category) counts as 0.0.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from inboxsort.models import Category, Priority, Result

MAX_LABELS_BYTES = 8 * 1024 * 1024


class LabelsError(ValueError):
    """The labels file is missing, malformed or does not match the run."""


@dataclass(frozen=True)
class Label:
    category: Category
    priority: Priority


@dataclass(frozen=True)
class ClassMetrics:
    category: Category
    precision: float
    recall: float
    f1: float
    support: int


@dataclass(frozen=True)
class Evaluation:
    labelled: int
    unlabelled: int
    category_accuracy: float
    priority_accuracy: float
    per_category: tuple[ClassMetrics, ...]
    confusion: dict[str, dict[str, int]]


def _ratio(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def evaluate(results: Sequence[Result], labels: Mapping[str, Label]) -> Evaluation:
    ids = {result.id for result in results}
    unknown = [message_id for message_id in labels if message_id not in ids]
    if unknown:
        raise LabelsError(f"{len(unknown)} label(s) name a message that is not in this run")
    pairs = [(labels[r.id], r.classification) for r in results if r.id in labels]
    confusion = {truth.value: dict.fromkeys(Category, 0) for truth in Category}
    for label, predicted in pairs:
        confusion[label.category.value][predicted.category] += 1
    per_category = []
    for category in Category:
        hits = confusion[category.value][category]
        guessed = sum(row[category] for row in confusion.values())
        support = sum(confusion[category.value].values())
        precision, recall = _ratio(hits, guessed), _ratio(hits, support)
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per_category.append(ClassMetrics(category, precision, recall, f1, support))
    return Evaluation(
        labelled=len(pairs),
        unlabelled=len(results) - len(pairs),
        category_accuracy=_ratio(sum(t.category is p.category for t, p in pairs), len(pairs)),
        priority_accuracy=_ratio(sum(t.priority is p.priority for t, p in pairs), len(pairs)),
        per_category=tuple(per_category),
        confusion={
            truth: {k.value: v for k, v in row.items()} for truth, row in confusion.items()
        },
    )


def load_labels(path: Path) -> dict[str, Label]:
    try:
        if path.stat().st_size > MAX_LABELS_BYTES:
            raise LabelsError(f"the labels file is larger than {MAX_LABELS_BYTES} bytes")
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise LabelsError(f"cannot read the labels {path.name}") from error
    except (json.JSONDecodeError, RecursionError) as error:
        raise LabelsError("the labels file is not valid JSON") from error
    if not isinstance(data, dict):
        raise LabelsError("the labels file must be one JSON object: id -> label")
    labels = {}
    for message_id, value in data.items():
        if not isinstance(value, dict) or set(value) != {"category", "priority"}:
            raise LabelsError('each label must be {"category": ..., "priority": ...}')
        try:
            labels[message_id] = Label(Category(value["category"]), Priority(value["priority"]))
        except ValueError as error:
            raise LabelsError("a label has an unknown category or priority") from error
    return labels
