"""Pluggable LLM providers for the retrieval-plus-rerank classifier.

Keys are read from the environment only and are never written to disk.
Anthropic Claude is preferred when ANTHROPIC_API_KEY is set. The existing
Gemini path (COPILOT_API_KEY) is kept. Tests inject MockProvider.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Protocol

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
DEFAULT_ANTHROPIC_MODEL = "claude-sonnet-4-5"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
TIMEOUT_S = 60


class LLMProvider(Protocol):
    name: str
    model: str

    def complete(self, prompt: str) -> str:
        """Return the model's text reply. Raise on transport or API failure."""


class ProviderError(RuntimeError):
    """Fixed, key-free error for a failed provider call."""


def _post_json(url: str, headers: dict, payload: dict, timeout: int = TIMEOUT_S) -> dict:
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        # Do not include response bodies: they can echo request headers.
        raise ProviderError(f"HTTP {e.code} from {url.split('/')[2]}") from None
    except (urllib.error.URLError, TimeoutError, ConnectionError, json.JSONDecodeError) as e:
        raise ProviderError(f"{type(e).__name__} calling {url.split('/')[2]}") from None


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, key: str | None = None, model: str | None = None, post=None):
        self.key = key if key is not None else os.environ.get("ANTHROPIC_API_KEY", "")
        self.model = model or os.environ.get("ANTHROPIC_MODEL") or DEFAULT_ANTHROPIC_MODEL
        self._post = post or _post_json
        if not self.key:
            raise ProviderError("ANTHROPIC_API_KEY is not set.")

    def complete(self, prompt: str) -> str:
        data = self._post(
            ANTHROPIC_URL,
            {
                "x-api-key": self.key,
                "anthropic-version": ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
            {
                "model": self.model,
                "max_tokens": 800,
                "temperature": 0,
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        parts = data.get("content") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        if not text.strip():
            raise ProviderError("Anthropic reply was empty.")
        return text


class GeminiProvider:
    name = "gemini"

    def __init__(self, key: str | None = None, model: str | None = None, post=None):
        self.key = key if key is not None else (
            os.environ.get("COPILOT_API_KEY") or os.environ.get("GEMINI_API_KEY") or ""
        )
        self.model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL
        self._post = post or _post_json
        if not self.key:
            raise ProviderError("COPILOT_API_KEY is not set.")

    def complete(self, prompt: str) -> str:
        data = self._post(
            GEMINI_URL,
            {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"},
            {
                "model": self.model,
                "temperature": 0,
                "response_format": {"type": "json_object"},
                "messages": [{"role": "user", "content": prompt}],
            },
        )
        try:
            text = data["choices"][0]["message"].get("content") or ""
        except (KeyError, IndexError, TypeError, AttributeError):
            raise ProviderError("Gemini reply was unreadable.") from None
        if not str(text).strip():
            raise ProviderError("Gemini reply was empty.")
        return str(text)


class MockProvider:
    """Deterministic stand-in for unit tests. `reply` is a string or a callable(prompt) -> str."""

    name = "mock"

    def __init__(self, reply, model: str = "mock"):
        self.reply = reply
        self.model = model
        self.prompts: list[str] = []

    def complete(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if callable(self.reply):
            return self.reply(prompt)
        return str(self.reply)


def available_provider_name() -> str | None:
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.environ.get("COPILOT_API_KEY") or os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    return None


def get_provider(name: str | None = None, **kwargs) -> LLMProvider:
    chosen = (name or os.environ.get("RERANK_PROVIDER") or available_provider_name() or "").strip().lower()
    if chosen == "anthropic":
        return AnthropicProvider(**kwargs)
    if chosen in {"gemini", "google"}:
        return GeminiProvider(**kwargs)
    if chosen == "mock":
        return MockProvider(kwargs.get("reply", "{}"), model=kwargs.get("model", "mock"))
    raise ProviderError("No LLM provider is configured. Set ANTHROPIC_API_KEY or COPILOT_API_KEY.")
