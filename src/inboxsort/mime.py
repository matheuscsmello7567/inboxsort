"""Defensive MIME parsing: raw bytes in, a bounded `Email` out. Never raises on bad input.

- The `compat32` policy is used: it does not run the modern header parser, whose worst cases
  are quadratic, and headers are decoded here with a length cap first.
- Header values lose CR, LF and other control characters; an encoded CR/LF is flagged as
  `header-injection`.
- Charsets are looked up first: an unknown one, or a bytes-to-bytes codec such as zlib_codec,
  falls back to UTF-8 with replacement and is flagged.
- HTML is reduced to text (scripts and styles dropped) and never rendered.
- Attachments are metadata only: name, type and encoded size. They are never decoded,
  extracted or saved.
- Links are collected as host names, for features; they are never fetched.
"""

from __future__ import annotations

import codecs
import re
from email import message_from_bytes
from email.errors import HeaderParseError
from email.header import decode_header, make_header
from email.message import Message
from email.parser import BytesHeaderParser
from email.policy import compat32
from email.utils import parseaddr
from html.parser import HTMLParser
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any, cast

from inboxsort.limits import DEFAULT_LIMITS, Limits
from inboxsort.models import Attachment, Email

KEPT_HEADERS = (
    "list-unsubscribe",
    "list-id",
    "precedence",
    "auto-submitted",
    "x-priority",
    "importance",
    "reply-to",
)
_SPACE = re.compile(r"[\t\n\r\v\f\u2028\u2029]")
_CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]")
_URL = re.compile(r"(?i)\bhttps?://([a-z0-9.-]{1,253})")
_SKIP_TAGS = {"script", "style", "head", "title"}
# Slack for "--" lines that are not boundaries (signatures, rules drawn with dashes).
_BOUNDARY_LINES_PER_PART = 4
_MAX_HEADER_BLOCK = 256 * 1024
_MAX_NAME = 100
_MAX_EXT = 16


class _State:
    def __init__(self, limits: Limits) -> None:
        self.limits = limits
        self.defects: list[str] = []
        self.parts = 0
        self.plain: list[str] = []
        self.html: list[str] = []
        self.attachments: list[Attachment] = []
        self.links: list[str] = []

    def flag(self, defect: str) -> None:
        if defect not in self.defects:
            self.defects.append(defect)


class _HtmlText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.chunks: list[str] = []
        self.hrefs: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in _SKIP_TAGS:
            self._skip += 1
        for name, value in attrs:
            if name in ("href", "src") and value:
                self.hrefs.append(value)
        self.chunks.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in _SKIP_TAGS and self._skip:
            self._skip -= 1
        self.chunks.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.chunks.append(data)


def parse_message(raw: bytes, message_id: str, limits: Limits = DEFAULT_LIMITS) -> Email:
    state = _State(limits)
    if len(raw) > limits.max_message_bytes:
        raw = raw[: limits.max_message_bytes]
        state.flag("truncated")
    raw = _cap_header_block(raw, state)
    # The stdlib parser builds one object per part before _walk can count them, so a
    # 10 MiB message of a million tiny parts costs a minute and hundreds of MiB. Every
    # part starts with a "--boundary" line: too many of those and only headers are read.
    if raw.count(b"\n--") > limits.max_parts * _BOUNDARY_LINES_PER_PART:
        message = _headers_only(raw)
        state.flag("too-many-parts")
    else:
        try:
            message = message_from_bytes(raw, policy=compat32)
        except RecursionError:
            # The stdlib parser recurses once per nesting level, before _walk can cap it.
            message = _headers_only(raw)
            state.flag("too-deep")
    name, address = parseaddr(_header(message, "from", state))
    subject = _header(message, "subject", state)
    present = {key.lower() for key in message}
    headers = {key: _header(message, key, state) for key in KEPT_HEADERS if key in present}
    _walk(message, 0, state)
    text = "\n".join(state.plain) if state.plain else "\n".join(state.html)
    text = text.replace("\x00", "")
    if len(text) > limits.max_text_chars:
        text = cut(text, limits.max_text_chars)
        state.flag("text-capped")
    _collect_links(text, state)
    return Email(
        id=message_id,
        sender=_clean(address).lower() if "@" in address else "",
        sender_name=_clean(name),
        subject=subject,
        text=text,
        headers=headers,
        attachments=tuple(state.attachments),
        link_hosts=tuple(state.links),
        defects=tuple(state.defects),
    )


def _header_end(raw: bytes) -> int:
    ends = [i for i in (raw.find(b"\r\n\r\n"), raw.find(b"\n\n")) if i >= 0]
    return min(ends, default=len(raw))


def _cap_header_block(raw: bytes, state: _State) -> bytes:
    """A million header lines cost seconds to parse: keep the first _MAX_HEADER_BLOCK
    bytes of headers (whole lines) and the body."""
    end = _header_end(raw)
    if end <= _MAX_HEADER_BLOCK:
        return raw
    state.flag("headers-capped")
    keep = raw.rfind(b"\n", 0, _MAX_HEADER_BLOCK) + 1
    return raw[:keep].rstrip(b"\r\n") + raw[end:]


def _headers_only(raw: bytes) -> Message:
    # Only the header block: even in headersonly mode the parser splits the whole body
    # into lines.
    head = raw[: _header_end(raw)][:_MAX_HEADER_BLOCK]
    message = BytesHeaderParser(policy=compat32).parsebytes(head)
    message.set_payload("")
    return message


def cut(text: str, limit: int) -> str:
    """Cuts at the last whitespace within `limit`: half an address or number would no
    longer look like one to the redactor."""
    if len(text) <= limit:
        return text
    head = text[: limit + 1]
    end = max(head.rfind(" "), head.rfind("\n"), head.rfind("\t"))
    return head[:end].rstrip() if end > 0 else ""


def _clean(value: str) -> str:
    return " ".join(_CONTROL.sub("", _SPACE.sub(" ", value)).split())


def _header(message: Message, name: str, state: _State) -> str:
    # raw_items: the stored value. get() would wrap 8-bit bytes in a lossy Header object.
    value = next((v for k, v in message.raw_items() if k.lower() == name), "")
    value = str(value)[: state.limits.max_header_chars * 4]
    # Raw 8-bit header bytes arrive as surrogate escapes: read them as UTF-8.
    value = value.encode("utf-8", "surrogateescape").decode("utf-8", "replace")
    try:
        chunks = decode_header(value)
        decoded = str(make_header(chunks))
    except (LookupError, UnicodeError, ValueError, HeaderParseError):
        state.flag("bad-header")
        return cut(_clean(value), state.limits.max_header_chars)
    for text, charset in chunks:
        # Only an encoded word can smuggle a CR or LF: folding is gone after decode_header.
        if charset is not None and isinstance(text, bytes) and re.search(rb"[\r\n]", text):
            state.flag("header-injection")
    decoded = decoded.encode("utf-8", "replace").decode("utf-8")
    return cut(_clean(decoded), state.limits.max_header_chars)


def _walk(part: Message, depth: int, state: _State) -> None:
    if depth > state.limits.max_depth:
        state.flag("too-deep")
        return
    state.parts += 1
    if state.parts > state.limits.max_parts:
        state.flag("too-many-parts")
        return
    payload = _payload(part, state)
    if isinstance(payload, list):
        for child in payload:  # compat32: a multipart payload is a list of Message
            _walk(cast(Message, child), depth + 1, state)
        return
    if _is_attachment(part):
        _attachment(part, state)
        return
    kind = part.get_content_type()
    if kind == "text/plain":
        state.plain.append(_decode(part, state))
    elif kind == "text/html":
        parser = _HtmlText()
        # Markup is several times its text; past this the text cap cuts it anyway, and
        # html.parser slows down on pathological input such as a run of "<".
        parser.feed(_decode(part, state)[: state.limits.max_text_chars * 4])
        parser.close()
        state.html.append("".join(parser.chunks))
        for href in parser.hrefs:
            _collect_links(href, state)


def _is_attachment(part: Message) -> bool:
    disposition = str(part.get("content-disposition", "")).split(";")[0].strip().lower()
    if disposition == "attachment":
        return True
    return part.get_content_maintype() not in ("text", "multipart", "message")


def _attachment(part: Message, state: _State) -> None:
    if len(state.attachments) >= state.limits.max_attachments:
        state.flag("too-many-attachments")
        return
    try:
        raw_name = part.get_filename() or ""
    except (LookupError, UnicodeError, ValueError):  # pragma: no cover - defensive
        raw_name = ""
    name = _clean(str(raw_name))
    name = PureWindowsPath(PurePosixPath(name).name).name
    if len(name) > _MAX_NAME:  # cut the middle, keep the extension that tells the risk
        dot = name.rfind(".")
        ext = name[dot:] if dot > 0 and len(name) - dot <= _MAX_EXT else ""
        name = name[: _MAX_NAME - len(ext)] + ext
    name = name or "unnamed"
    payload = _payload(part, state)
    size = len(payload) if isinstance(payload, str) else 0
    state.attachments.append(Attachment(name, _clean(part.get_content_type()), size))


def _payload(part: Message, state: _State, *, decode: bool = False) -> Any:
    """get_payload, which re-decodes 8-bit text with the declared charset and lets
    UnicodeError out for charsets such as idna or undefined: retry as UTF-8."""
    try:
        return part.get_payload(decode=True) if decode else part.get_payload()
    except (UnicodeError, LookupError):
        state.flag("bad-charset")
        part.set_param("charset", "utf-8")  # UTF-8 with "replace" cannot fail
    return part.get_payload(decode=True) if decode else part.get_payload()


def _decode(part: Message, state: _State) -> str:
    data = _payload(part, state, decode=True)
    body = data if isinstance(data, bytes) else b""
    charset = part.get_content_charset() or "utf-8"
    try:
        if not codecs.lookup(charset)._is_text_encoding:
            raise LookupError(charset)
    except (LookupError, ValueError):  # ValueError: a NUL in the name
        state.flag("bad-charset")
        charset = "utf-8"
    try:
        return body.decode(charset, "replace")
    except (UnicodeError, LookupError):  # idna and undefined refuse "replace"
        state.flag("bad-charset")
        return body.decode("utf-8", "replace")


def _collect_links(text: str, state: _State) -> None:
    for match in _URL.finditer(text):
        if len(state.links) >= state.limits.max_links:
            return
        host = match.group(1).lower().strip(".")
        if host and host not in state.links:
            state.links.append(host)
