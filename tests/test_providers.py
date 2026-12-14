from __future__ import annotations

import pytest

from inboxsort.llm import LlmSettings
from inboxsort.ports import CompletionRequest, HttpReply, ProviderError
from inboxsort.providers.anthropic import AnthropicProvider
from inboxsort.providers.common import checked_json
from inboxsort.providers.openai_compat import OpenAICompatProvider
from tests.fakes import FakeTransport, anthropic_reply, openai_reply

ANTHROPIC = LlmSettings.for_provider("anthropic", model=None, base_url=None)
OPENAI = LlmSettings.for_provider("openai", model="m1", base_url=None)
REQUEST = CompletionRequest("sys", "user")


def test_anthropic_request_and_reply() -> None:
    wire = FakeTransport(anthropic_reply("hello"))
    provider = AnthropicProvider(ANTHROPIC, "sk-test", wire)
    assert provider.complete(REQUEST).text == "hello"
    url, headers, payload, timeout = wire.calls[0]
    assert url == "https://api.anthropic.com/v1/messages"
    assert headers["x-api-key"] == "sk-test"
    assert payload["temperature"] == 0
    assert payload["system"] == "sys"
    assert payload["messages"] == [{"role": "user", "content": "user"}]
    assert timeout == ANTHROPIC.timeout_s
    assert "sk-test" not in repr(provider)


def test_openai_request_and_reply() -> None:
    wire = FakeTransport(openai_reply("hi"))
    provider = OpenAICompatProvider(OPENAI, "sk-o", wire)
    assert provider.complete(REQUEST).text == "hi"
    url, headers, payload, _ = wire.calls[0]
    assert url == "https://api.openai.com/v1/chat/completions"
    assert headers == {"Authorization": "Bearer sk-o"}
    assert payload["model"] == "m1"
    assert payload["temperature"] == 0
    assert payload["messages"][0] == {"role": "system", "content": "sys"}
    assert "sk-o" not in repr(provider)


def test_openai_without_key_sends_no_auth_header() -> None:
    wire = FakeTransport(openai_reply("hi"))
    OpenAICompatProvider(OPENAI, None, wire).complete(REQUEST)
    assert wire.calls[0][1] == {}


@pytest.mark.parametrize(
    ("status", "kind"),
    [
        (401, "auth"),
        (403, "auth"),
        (429, "rate_limited"),
        (500, "server_error"),
        (404, "http_404"),
    ],
)
def test_http_errors_become_fixed_kinds(status: int, kind: str) -> None:
    for provider in (
        AnthropicProvider(ANTHROPIC, "k", FakeTransport(HttpReply(status, b"echo k"))),
        OpenAICompatProvider(OPENAI, "k", FakeTransport(HttpReply(status, b"echo k"))),
    ):
        with pytest.raises(ProviderError, match=f"^{kind}$"):
            provider.complete(REQUEST)


@pytest.mark.parametrize(
    "body",
    [
        b"not json",
        b"[]",
        b'{"content": "x"}',
        b'{"content": []}',
        b'{"content": [{"type": "text", "text": 5}]}',
        b'{"content": [{"type": "tool_use"}]}',
        b"\xff",
    ],
)
def test_anthropic_bad_bodies(body: bytes) -> None:
    with pytest.raises(ProviderError, match="bad_response"):
        AnthropicProvider(ANTHROPIC, "k", FakeTransport(HttpReply(200, body))).complete(REQUEST)


@pytest.mark.parametrize(
    "body",
    [
        b'{"choices": []}',
        b'{"choices": ["x"]}',
        b'{"choices": [{"message": "x"}]}',
        b'{"choices": [{"message": {"content": null}}]}',
    ],
)
def test_openai_bad_bodies(body: bytes) -> None:
    with pytest.raises(ProviderError, match="bad_response"):
        OpenAICompatProvider(OPENAI, "k", FakeTransport(HttpReply(200, body))).complete(REQUEST)


def test_transport_errors_pass_through() -> None:
    wire = FakeTransport(ProviderError("timeout"))
    with pytest.raises(ProviderError, match="timeout"):
        AnthropicProvider(ANTHROPIC, "k", wire).complete(REQUEST)


@pytest.mark.parametrize(
    "body", [b"[" * 200_000, b'{"x": ' + b"9" * 5000 + b"}"], ids=["deep", "huge-int"]
)
def test_hostile_json_from_the_provider_is_a_bad_response(body: bytes) -> None:
    with pytest.raises(ProviderError, match="bad_response") as caught:
        checked_json(HttpReply(200, body))
    assert caught.value.__suppress_context__
