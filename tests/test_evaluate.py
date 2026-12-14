from __future__ import annotations

import json
from pathlib import Path

import pytest

from inboxsort.evaluate import Label, LabelsError, evaluate, load_labels
from inboxsort.models import Category, Classification, Priority, Result

C, P = Category, Priority


def _result(message_id: str, category: Category, priority: Priority) -> Result:
    return Result(message_id, "s", Classification(category, priority, "rules"))


def test_metrics() -> None:
    results = [
        _result("a", C.BILLING, P.HIGH),
        _result("b", C.BILLING, P.NORMAL),
        _result("c", C.PROMOTION, P.LOW),
        _result("d", C.OTHER, P.NORMAL),
    ]
    labels = {
        "a": Label(C.BILLING, P.HIGH),
        "b": Label(C.IMPORTANT, P.NORMAL),
        "c": Label(C.PROMOTION, P.NORMAL),
    }
    report = evaluate(results, labels)
    assert report.labelled == 3
    assert report.unlabelled == 1
    assert report.category_accuracy == pytest.approx(2 / 3)
    assert report.priority_accuracy == pytest.approx(2 / 3)
    billing = next(m for m in report.per_category if m.category is C.BILLING)
    assert billing.precision == pytest.approx(0.5)
    assert billing.recall == pytest.approx(1.0)
    assert billing.f1 == pytest.approx(2 / 3)
    assert billing.support == 1
    important = next(m for m in report.per_category if m.category is C.IMPORTANT)
    assert (important.precision, important.recall, important.f1) == (0.0, 0.0, 0.0)
    assert report.confusion["important"]["billing"] == 1
    assert report.confusion["billing"]["billing"] == 1
    assert [m.category for m in report.per_category] == list(Category)


def test_no_labelled_message_gives_zero_not_a_crash() -> None:
    report = evaluate([_result("a", C.OTHER, P.LOW)], {})
    assert report.labelled == 0
    assert report.category_accuracy == 0.0


def test_label_for_a_message_not_in_the_run_is_an_error() -> None:
    with pytest.raises(LabelsError, match="1 label"):
        evaluate([], {"ghost": Label(C.OTHER, P.LOW)})


def test_load_labels(tmp_path: Path) -> None:
    path = tmp_path / "labels.json"
    path.write_text(json.dumps({"a.eml": {"category": "billing", "priority": "high"}}))
    assert load_labels(path) == {"a.eml": Label(C.BILLING, P.HIGH)}


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        "[]",
        '{"a": "billing"}',
        '{"a": {"category": "spam", "priority": "high"}}',
        '{"a": {"category": "billing", "priority": "urgent"}}',
        '{"a": {"category": "billing"}}',
        '{"a": {"category": "billing", "priority": "low", "extra": 1}}',
        "[" * 100_000,
    ],
)
def test_bad_labels_are_refused(tmp_path: Path, content: str) -> None:
    path = tmp_path / "labels.json"
    path.write_text(content)
    with pytest.raises(LabelsError):
        load_labels(path)


def test_unreadable_or_huge_labels(tmp_path: Path) -> None:
    with pytest.raises(LabelsError, match="cannot read"):
        load_labels(tmp_path / "missing.json")
    big = tmp_path / "big.json"
    big.write_bytes(b" " * (8 * 1024 * 1024 + 1))
    with pytest.raises(LabelsError, match="larger"):
        load_labels(big)
