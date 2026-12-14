"""OpenAI-compatible chat completions adapter: OpenAI, Ollama, LM Studio, vLLM and others."""

from __future__ import annotations

from inboxsort.llm import LlmSettings
from inboxsort.ports import Completion, CompletionRequest, ProviderError, Transport
from inboxsort.providers.common import checked_json


class OpenAICompatProvider:
    def __init__(self, settings: LlmSettings, api_key: str | None, transport: Transport) -> None:
        self._settings = settings
        self._key = api_key
        self._transport = transport

    def __repr__(self) -> str:
        return f"OpenAICompatProvider(model={self._settings.model!r})"  # never the key

    def complete(self, request: CompletionRequest) -> Completion:
        settings = self._settings
        headers = {} if self._key is None else {"Authorization": f"Bearer {self._key}"}
        reply = self._transport.post_json(
            f"{settings.base_url}/chat/completions",
            headers,
            {
                "model": settings.model,
                "max_tokens": settings.max_output_tokens,
                "temperature": 0,
                "messages": [
                    {"role": "system", "content": request.system},
                    {"role": "user", "content": request.user},
                ],
            },
            settings.timeout_s,
        )
        data = checked_json(reply)
        choices = data.get("choices")
        if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
            raise ProviderError("bad_response")
        message = choices[0].get("message")
        text = message.get("content") if isinstance(message, dict) else None
        if not isinstance(text, str):
            raise ProviderError("bad_response")
        return Completion(text)
