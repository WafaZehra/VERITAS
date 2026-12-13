"""The LLM interface, plus a Claude implementation that talks to the HTTP API directly.

Everything else in VERITAS depends only on ``LLMClient``, so tests use a fake and the provider
can be swapped. The Claude client asks for JSON only, parses it defensively, and retries once if
the reply was not valid JSON.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Protocol

import httpx

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-sonnet-5-5"


class LLMError(Exception):
    """The model could not be reached, refused, was cut off, or did not return usable JSON."""


class LLMClient(Protocol):
    name: str

    def complete_json(self, system: str, user: str) -> dict[str, Any]:
        """Send a prompt and return the model's reply parsed as a JSON object."""
        ...


def parse_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object from model output, tolerating code fences and surrounding prose."""
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.IGNORECASE)
    candidates = [cleaned]
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise ValueError("no JSON object found in model output")


class ClaudeClient:
    def __init__(
        self,
        api_key: str | None = None,
        *,
        model: str | None = None,
        client: httpx.Client | None = None,
        max_tokens: int = 4096,
    ) -> None:
        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise LLMError("ANTHROPIC_API_KEY is not set")
        self._headers = {
            "x-api-key": key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        }
        self.name = model or os.environ.get("VERITAS_LLM_MODEL", DEFAULT_MODEL)
        self._client = client or httpx.Client(timeout=120.0)
        self._max_tokens = max_tokens

    def complete_json(self, system: str, user: str) -> dict[str, Any]:
        messages: list[dict[str, str]] = [{"role": "user", "content": user}]
        for attempt in range(2):
            text = self._send(system, messages)
            try:
                return parse_json_object(text)
            except ValueError:
                if attempt == 1:
                    raise LLMError("the model did not return valid JSON") from None
                messages += [
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": "That was not valid JSON. Reply with only the JSON object.",
                    },
                ]
        raise LLMError("unreachable")  # pragma: no cover

    def _send(self, system: str, messages: list[dict[str, str]]) -> str:
        body = {
            "model": self.name,
            "max_tokens": self._max_tokens,
            "system": system,
            "messages": messages,
        }
        try:
            resp = self._client.post(API_URL, headers=self._headers, json=body)
            resp.raise_for_status()
            data = resp.json()
        except httpx.HTTPStatusError as exc:
            raise LLMError(
                f"Claude API returned {exc.response.status_code}: {exc.response.text[:200]}"
            ) from exc
        except httpx.HTTPError as exc:
            raise LLMError(f"could not reach the Claude API: {exc}") from exc
        if data.get("stop_reason") == "max_tokens":
            raise LLMError("the reply was cut off (max_tokens); the transcript may be too long")
        blocks = data.get("content", [])
        return "".join(b.get("text", "") for b in blocks if b.get("type") == "text")


# ------------------------------------------------------------------ free / other providers

# Base URLs of services that speak the OpenAI "chat completions" protocol.
OPENAI_COMPAT_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
    "ollama": "http://localhost:11434/v1",  # runs on your own PC, free, no key
}
_KEY_VARS = {
    "claude": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "groq": "GROQ_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
}


class OpenAICompatClient:
    """Any provider that exposes ``POST {base_url}/chat/completions`` (Gemini, Groq, OpenRouter,
    Ollama...). The model id is always supplied by the caller because free model names change."""

    def __init__(
        self,
        api_key: str | None,
        *,
        base_url: str,
        model: str,
        client: httpx.Client | None = None,
        max_tokens: int = 4096,
        json_mode: bool = True,
    ) -> None:
        self.name = model
        self._url = base_url.rstrip("/") + "/chat/completions"
        self._headers = {"content-type": "application/json"}
        if api_key:
            self._headers["authorization"] = f"Bearer {api_key}"
        self._client = client or httpx.Client(timeout=180.0)
        self._max_tokens = max_tokens
        self._json_mode = json_mode

    def complete_json(self, system: str, user: str) -> dict[str, Any]:
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        for attempt in range(2):
            text = self._send(messages)
            try:
                return parse_json_object(text)
            except ValueError:
                if attempt == 1:
                    raise LLMError("the model did not return valid JSON") from None
                messages += [
                    {"role": "assistant", "content": text},
                    {
                        "role": "user",
                        "content": "That was not valid JSON. Reply with only the JSON object.",
                    },
                ]
        raise LLMError("unreachable")  # pragma: no cover

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        try:
            return self._client.post(self._url, headers=self._headers, json=body)
        except httpx.HTTPError as exc:
            raise LLMError(f"could not reach the model service: {exc}") from exc

    def _send(self, messages: list[dict[str, str]]) -> str:
        body: dict[str, Any] = {
            "model": self.name,
            "messages": messages,
            "max_tokens": self._max_tokens,
        }
        if self._json_mode:
            body["response_format"] = {"type": "json_object"}
        resp = self._post(body)
        if resp.status_code == 400 and self._json_mode:
            body.pop("response_format")  # this model does not support JSON mode; ask in text only
            resp = self._post(body)
        if resp.status_code >= 400:
            raise LLMError(f"model service returned {resp.status_code}: {resp.text[:300]}")
        try:
            choice = resp.json()["choices"][0]
            if choice.get("finish_reason") == "length":
                raise LLMError("the reply was cut off (max_tokens); the transcript may be too long")
            return choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise LLMError("unexpected response from the model service") from exc


def make_llm_client(env: dict[str, str] | None = None) -> LLMClient:
    """Build the LLM client from environment variables.

    VERITAS_LLM_PROVIDER = claude | gemini | groq | openrouter | ollama   (optional: if unset,
    the first of ANTHROPIC_API_KEY, GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY that is set
    is used). VERITAS_LLM_MODEL is required for every provider except claude.
    """
    env = dict(os.environ if env is None else env)
    provider = env.get("VERITAS_LLM_PROVIDER", "").strip().lower()
    if not provider:
        provider = next((p for p, var in _KEY_VARS.items() if env.get(var)), "")
    if not provider:
        raise LLMError(
            "no LLM configured: set GEMINI_API_KEY (free), GROQ_API_KEY (free) or "
            "ANTHROPIC_API_KEY, or VERITAS_LLM_PROVIDER=ollama"
        )
    model = env.get("VERITAS_LLM_MODEL", "").strip()
    if provider == "claude":
        return ClaudeClient(env.get("ANTHROPIC_API_KEY"), model=model or None)
    if provider not in OPENAI_COMPAT_URLS:
        raise LLMError(f"unknown VERITAS_LLM_PROVIDER: {provider!r}")
    if not model:
        raise LLMError(f"set VERITAS_LLM_MODEL to a model id available on {provider}")
    key = env.get(_KEY_VARS.get(provider, ""), "")
    if provider != "ollama" and not key:
        raise LLMError(f"{_KEY_VARS[provider]} is not set")
    return OpenAICompatClient(
        key or None,
        base_url=env.get("VERITAS_LLM_BASE_URL") or OPENAI_COMPAT_URLS[provider],
        model=model,
    )
