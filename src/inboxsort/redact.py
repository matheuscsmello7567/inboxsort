"""Masks what identifies a person before text leaves the process (reports, the LLM prompt).

E-mail addresses, links and long digit runs (phones, CPF, cards, account numbers) are masked.
A heuristic: it narrows the leak, it does not make arbitrary text anonymous.
"""

from __future__ import annotations

import re

_EMAIL = re.compile(r"(?:[\w.+%-]{1,64}|\"[^\"\r\n]{1,64}\")@[\w-]{1,63}(?:\.[\w-]{1,63})+")
# "joao at example.com", "joao at example dot com", "joao arroba example ponto com"
_SPELLED = re.compile(
    r"(?i)[\w.+-]{1,64}\s+(?:at|arroba)\s+[\w-]{1,63}"
    r"(?:\.[\w-]{1,63}|\s+(?:dot|ponto)\s+[\w-]{1,63})+"
)
_LINK = re.compile(r"(?i)\b(?:https?://|www\.)[^\s<>\"']{1,2000}")
_NUMBER = re.compile(r"\+?\(?\d[\d .()/-]{4,40}\d")
_MIN_DIGITS = 8


def _number(match: re.Match[str]) -> str:
    text = match.group(0)
    return "[number]" if sum(ch.isdigit() for ch in text) >= _MIN_DIGITS else text


def redact(text: str) -> str:
    text = _EMAIL.sub("[email]", text)
    text = _SPELLED.sub("[email]", text)
    text = _LINK.sub("[link]", text)
    return _NUMBER.sub(_number, text)
