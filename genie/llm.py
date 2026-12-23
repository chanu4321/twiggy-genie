"""The model behind Genie: free Nemotron on OpenRouter, and Groq's Qwen when that fails.

Both speak the OpenAI chat API, so one client class covers both. A reply is streamed:
text pieces as they come, then the full message with any tool calls at the end.
"""

import os
import re
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI, RateLimitError


@dataclass
class Provider:
    name: str
    base_url: str
    key_env: str
    model: str
    extra_body: dict = field(default_factory=dict)

    @property
    def api_key(self) -> str | None:
        return os.environ.get(self.key_env)


def providers() -> list[Provider]:
    """Main model first, fallback second. Model ids can be changed without a code change."""
    return [
        Provider("openrouter", "https://openrouter.ai/api/v1", "OPENROUTER_API_KEY",
                 os.environ.get("GENIE_MODEL", "nvidia/nemotron-3.5-lightning:free"),
                 extra_body={"reasoning": {"exclude": True}}),
        Provider("groq", "https://api.groq.com/openai/v1", "GROQ_API_KEY",
                 os.environ.get("GENIE_FALLBACK_MODEL", "qwen/qwen3.8-27b")),
    ]


class LLMUnavailable(Exception):
    """No provider has a key, or every provider failed."""


# Errors worth trying the other provider for: rate limits, timeouts, network and server trouble.
RETRYABLE = (RateLimitError, APITimeoutError, APIConnectionError)


def _retryable(exc: Exception) -> bool:
    if isinstance(exc, RETRYABLE):
        return True
    return isinstance(exc, APIStatusError) and (exc.status_code >= 500 or exc.status_code in (402, 404, 408))


THINK = re.compile(r"<think>.*?</think>\s*", re.S)


@dataclass
class Reply:
    content: str
    tool_calls: list[dict]
    model: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


def _usage(chunk) -> tuple[int, int] | None:
    """Token counts, when the provider sends them on a chunk (OpenRouter in .usage, Groq in x_groq.usage)."""
    usage = getattr(chunk, "usage", None)
    if usage is None:
        extra = (getattr(chunk, "model_extra", None) or {}).get("x_groq") or {}
        usage = extra.get("usage") if isinstance(extra, dict) else None
    if usage is None:
        return None
    get = usage.get if isinstance(usage, dict) else lambda k, d=0: getattr(usage, k, d)
    return int(get("prompt_tokens", 0) or 0), int(get("completion_tokens", 0) or 0)


async def _stream_one(p: Provider, messages: list[dict], tools: list[dict], tool_choice,
                      http_client=None) -> AsyncIterator:
    client = AsyncOpenAI(api_key=p.api_key, base_url=p.base_url, timeout=45, max_retries=0, http_client=http_client)
    stream = await client.chat.completions.create(
        model=p.model, messages=messages, tools=tools or None,
        tool_choice=tool_choice if tools else None, stream=True, temperature=0.2, extra_body=p.extra_body or None,
    )
    text, calls, in_think, tokens = "", {}, False, (0, 0)
    async for chunk in stream:
        tokens = _usage(chunk) or tokens
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        for tc in delta.tool_calls or []:
            slot = calls.setdefault(tc.index, {"id": "", "name": "", "arguments": ""})
            slot["id"] = tc.id or slot["id"]
            if tc.function:
                slot["name"] += tc.function.name or ""
                slot["arguments"] += tc.function.arguments or ""
        piece = delta.content or ""
        if piece:
            text += piece
            # Some models write their reasoning between <think> tags; it is never shown to the user.
            if "<think>" in piece:
                in_think = True
            if not in_think:
                yield ("text", piece)
            if "</think>" in piece:
                in_think = False
    tool_calls = [{"id": c["id"] or f"call_{i}", "type": "function",
                   "function": {"name": c["name"], "arguments": c["arguments"] or "{}"}}
                  for i, c in sorted(calls.items())]
    yield ("done", Reply(THINK.sub("", text).strip(), tool_calls, f"{p.name}:{p.model}", *tokens))


async def stream_reply(messages: list[dict], tools: list[dict], tool_choice="auto") -> AsyncIterator:
    """Yield ("text", piece) events, then ("done", Reply). Falls back to the next provider
    if one fails before it has said anything."""
    ready = [p for p in providers() if p.api_key]
    if not ready:
        raise LLMUnavailable("No model key is set (OPENROUTER_API_KEY or GROQ_API_KEY).")
    failures: list[str] = []
    for p in ready:
        started = False
        try:
            async for event in _stream_one(p, messages, tools, tool_choice):
                started = started or event[0] == "text"
                yield event
            return
        except Exception as exc:  # noqa: BLE001 - decide below whether another provider may help
            if started or not _retryable(exc):
                raise
            failures.append(f"{p.name} {type(exc).__name__} {getattr(exc, 'status_code', '')}".strip())
    raise LLMUnavailable("Every model provider failed: " + "; ".join(failures))
