"""Small Gemini Flash streaming client for function calling over REST.

Plain httpx keeps the dependency list small and lets tests fake the stream.
"""

import json
import os
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import settings

# Google's current free-tier Flash model; override with GEMINI_MODEL if needed.
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


class LLMError(Exception):
    """Clean, user-safe failure from the LLM provider."""

    def __init__(self, code: str, message: str, retry_after: str | None = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.retry_after = retry_after


@dataclass
class TextDelta:
    text: str
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class FunctionCall:
    name: str
    arguments: dict[str, Any]
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass
class Usage:
    # Token counts reported by the model API; None when the API does not report them.
    prompt_tokens: int | None = None
    response_tokens: int | None = None
    total_tokens: int | None = None


def _error_for_status(status: int, retry_after: str | None = None) -> LLMError:
    if status == 429:
        return LLMError(
            "RATE_LIMITED",
            "The AI service is busy. Please wait a moment and try again.",
            retry_after=retry_after,
        )
    if status in (401, 403):
        return LLMError("LLM_AUTH_ERROR", "The AI service rejected the API key. Check GEMINI_API_KEY.")
    if status >= 500:
        return LLMError("LLM_UNAVAILABLE", "The AI service is temporarily unavailable. Try again.")
    return LLMError("LLM_ERROR", "The AI service rejected the request.")


class GeminiClient:
    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.api_key = api_key if api_key is not None else settings.gemini_api_key
        self.model = model or settings.gemini_model or DEFAULT_MODEL
        self.base_url = (base_url or os.getenv("GEMINI_API_BASE", DEFAULT_BASE_URL)).rstrip("/")
        self.http_client = http_client

    def _post(self, url: str, body: dict[str, Any]):
        # Pass the key in a header so it never appears in request URLs or logs.
        kwargs = {"params": {"alt": "sse"}, "headers": {"x-goog-api-key": self.api_key}, "json": body}
        if self.http_client is not None:
            return self.http_client.stream("POST", url, **kwargs)
        return httpx.stream("POST", url, timeout=httpx.Timeout(60.0, connect=10.0), **kwargs)

    def stream(
        self, *, system_prompt: str, contents: list[dict[str, Any]], tools: list[dict[str, Any]]
    ) -> Iterator[TextDelta | FunctionCall | Usage]:
        if not self.api_key:
            raise LLMError("LLM_NOT_CONFIGURED", "The AI service is not configured. Set GEMINI_API_KEY.")
        url = f"{self.base_url}/models/{self.model}:streamGenerateContent"
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": contents,
            "tools": [{"functionDeclarations": tools}],
            "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 1024},
        }
        try:
            with self._post(url, body) as response:
                if response.status_code != 200:
                    response.read()
                    raise _error_for_status(
                        response.status_code, response.headers.get("retry-after")
                    )
                for line in response.iter_lines():
                    if not line or not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if not data or data == "[DONE]":
                        continue
                    try:
                        payload = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(payload, list):
                        chunks = payload
                    else:
                        chunks = [payload]
                    for chunk in chunks:
                        if "error" in chunk:
                            status = int(chunk["error"].get("code", 500))
                            raise _error_for_status(status)
                        usage = chunk.get("usageMetadata") or chunk.get("usage_metadata")
                        if isinstance(usage, dict):
                            yield Usage(
                                prompt_tokens=usage.get("promptTokenCount"),
                                response_tokens=usage.get("candidatesTokenCount"),
                                total_tokens=usage.get("totalTokenCount"),
                            )
                        for candidate in chunk.get("candidates", []) or []:
                            content = candidate.get("content") or {}
                            for part in content.get("parts", []) or []:
                                if "functionCall" in part:
                                    call = part["functionCall"]
                                    yield FunctionCall(
                                        name=call.get("name", ""),
                                        arguments=call.get("args", {}) or {},
                                        raw=part,
                                    )
                                elif "text" in part:
                                    yield TextDelta(text=part["text"], raw=part)
        except LLMError:
            raise
        except httpx.TimeoutException as exc:
            raise LLMError("LLM_TIMEOUT", "The AI service took too long to answer. Try again.") from exc
        except httpx.HTTPError as exc:
            raise LLMError("LLM_UNAVAILABLE", "Could not reach the AI service. Try again.") from exc
