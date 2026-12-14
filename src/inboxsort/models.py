"""Domain types. An Email holds untrusted text; nothing here prints it."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from inboxsort.redact import redact


class Category(StrEnum):
    IMPORTANT = "important"
    BILLING = "billing"
    PROMOTION = "promotion"
    NOTIFICATION = "notification"
    OTHER = "other"


class Priority(StrEnum):
    HIGH = "high"
    NORMAL = "normal"
    LOW = "low"


@dataclass(frozen=True)
class Attachment:
    filename: str
    content_type: str
    size: int


@dataclass(frozen=True)
class Email:
    id: str
    sender: str
    sender_name: str
    subject: str
    text: str
    headers: Mapping[str, str] = field(default_factory=dict)
    attachments: tuple[Attachment, ...] = ()
    link_hosts: tuple[str, ...] = ()
    defects: tuple[str, ...] = ()

    def __repr__(self) -> str:
        # The default repr would print the body and the address into any traceback.
        return f"Email(id={self.id!r}, defects={self.defects!r})"


@dataclass(frozen=True)
class Classification:
    category: Category
    priority: Priority
    source: str
    reasons: tuple[str, ...] = ()
    flags: tuple[str, ...] = ()
    reply: str | None = None


@dataclass(frozen=True)
class Result:
    """One message as it goes into the report: no body, no address."""

    id: str
    subject: str
    classification: Classification

    @property
    def shown_id(self) -> str:
        """The id as reports and the console show it. The id is a file name (and folder),
        which exporters often build from the sender and the subject: it is redacted like
        the subject. The raw id stays in memory, to match labels."""
        return redact(self.id)
