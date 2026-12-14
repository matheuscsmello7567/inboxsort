"""What the HTTP adapters share: status -> fixed error kind, strict JSON decoding.

Error bodies are never read into a message: a provider may echo the request (and the key).
"""

from __future__ import annotations

import json
from typing import Any

from inboxsort.ports import HttpReply, ProviderError


def checked_json(reply: HttpReply) -> dict[str, Any]:
    status = reply.status
    if status in (401, 403):
        raise ProviderError("auth")
    if status == 429:
        raise ProviderError("rate_limited")
    if status >= 500:
        raise ProviderError("server_error")
    if status != 200:
        raise ProviderError(f"http_{status}")
    try:
        data = json.loads(reply.body)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError, ValueError):
        # RecursionError: "[[[[..."; ValueError: an integer past int_max_str_digits.
        raise ProviderError("bad_response") from None
    if not isinstance(data, dict):
        raise ProviderError("bad_response")
    return data
