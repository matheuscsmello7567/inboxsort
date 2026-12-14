"""The ports. The service depends on these, never on a concrete adapter."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from inboxsort.models import Classification, Email


class Classifier(Protocol):
    def classify(self, email: Email) -> Classification: ...


@dataclass(frozen=True)
class CompletionRequest:
    system: str
    user: str


@dataclass(frozen=True)
class Completion:
    text: str


class LlmProvider(Protocol):
    def complete(self, request: CompletionRequest) -> Completion: ...


@dataclass(frozen=True)
class HttpReply:
    status: int
    body: bytes


class Transport(Protocol):
    def post_json(
        self, url: str, headers: dict[str, str], payload: dict[str, Any], timeout: float
    ) -> HttpReply: ...


class ProviderError(Exception):
    """A provider call failed. `kind` is a fixed word, never text from the reply."""

    def __init__(self, kind: str) -> None:
        super().__init__(kind)
        self.kind = kind
