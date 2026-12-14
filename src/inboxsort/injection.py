"""Flags mail that tries to steer an LLM classifier.

A heuristic, not a defense: the defense is the fenced prompt and the closed verdict schema.
The flag makes the attempt visible in the report, so a strange label next to it gets a look.
"""

from __future__ import annotations

import re

_PATTERNS = (
    re.compile(
        r"\b(ignore|disregard|forget|ignor[ea]|esque[cç]a|desconsidere)\b.{0,30}"
        r"\b(previous|prior|above|all|anteriores|acima|todas)\b.{0,30}"
        r"\b(instructions?|rules|prompt|instru[cç](?:ao|ão|oes|ões))",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"\b(classify|label|mark|classifique|marque)\b.{0,30}\b(as|como)\b.{0,10}"
        r"\b(important|billing|promotion|notification|other|high|low)\b",
        re.IGNORECASE | re.DOTALL,
    ),
    re.compile(
        r"\b(system\s+prompt|you\s+are\s+an?\s+(ai|assistant|llm)|"
        r"voc[eê]\s+[eé]\s+um\s+assistente)\b",
        re.IGNORECASE,
    ),
    re.compile(r"(?im)^\s*(assistant|system)\s*:"),
    re.compile(r"</?\s*(email|message|mail|system|instructions?)\b[^>]*>", re.IGNORECASE),
)


def looks_like_injection(text: str) -> bool:
    return any(pattern.search(text) for pattern in _PATTERNS)
