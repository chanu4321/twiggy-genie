"""The model fallback: Nemotron first, Groq's Qwen when the first fails before saying anything."""

import asyncio

import httpx
import pytest
from openai import RateLimitError

import genie.llm as llm


def collect(gen):
    async def run():
        return [e async for e in gen]
    return asyncio.run(run())


def rate_limited():
    response = httpx.Response(429, request=httpx.Request("POST", "https://openrouter.ai/api/v1/chat/completions"))
    return RateLimitError("rate limited", response=response, body=None)


def test_no_keys_means_unavailable(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    with pytest.raises(llm.LLMUnavailable):
        collect(llm.stream_reply([], []))


def test_rate_limit_falls_back_to_groq(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k1")
    monkeypatch.setenv("GROQ_API_KEY", "k2")
    used = []

    async def fake(p, messages, tools, tool_choice):
        used.append(p.name)
        if p.name == "openrouter":
            raise rate_limited()
        yield ("text", "hi")
        yield ("done", llm.Reply("hi", [], p.model))

    monkeypatch.setattr(llm, "_stream_one", fake)
    events = collect(llm.stream_reply([], []))
    assert used == ["openrouter", "groq"] and events[-1][1].content == "hi"


def test_both_failing_is_unavailable(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "k1")
    monkeypatch.setenv("GROQ_API_KEY", "k2")

    async def fake(p, messages, tools, tool_choice):
        raise rate_limited()
        yield  # pragma: no cover

    monkeypatch.setattr(llm, "_stream_one", fake)
    with pytest.raises(llm.LLMUnavailable):
        collect(llm.stream_reply([], []))


def test_think_tags_are_removed():
    assert llm.THINK.sub("", "<think>plan</think>Your order is ready.") == "Your order is ready."


def test_streamed_tool_call_pieces_are_joined(monkeypatch):
    """A real streamed answer, as OpenAI-style chunks: a tool call split into pieces, then text."""
    import json

    def chunk(delta):
        return "data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m",
                                      "choices": [{"index": 0, "delta": delta, "finish_reason": None}]}) + "\n\n"

    body = "".join([
        chunk({"role": "assistant", "tool_calls": [{"index": 0, "id": "call_1", "type": "function",
                                                     "function": {"name": "get_menu", "arguments": ""}}]}),
        chunk({"tool_calls": [{"index": 0, "function": {"arguments": '{"restaurant_'}}]}),
        chunk({"tool_calls": [{"index": 0, "function": {"arguments": 'id": "R001"}'}}]}),
        chunk({"content": "<think>pick</think>"}),
        chunk({"content": "Looking now."}),
        "data: [DONE]\n\n",
    ])
    transport = httpx.MockTransport(lambda request: httpx.Response(
        200, headers={"content-type": "text/event-stream"}, content=body.encode()))
    monkeypatch.setenv("TEST_MODEL_KEY", "k")
    provider = llm.Provider("test", "https://example.test/v1", "TEST_MODEL_KEY", "m")
    tools = [{"type": "function", "function": {"name": "get_menu", "parameters": {"type": "object"}}}]
    events = collect(llm._stream_one(provider, [{"role": "user", "content": "menu"}], tools, "auto",
                                     http_client=httpx.AsyncClient(transport=transport)))
    texts = [e[1] for e in events if e[0] == "text"]
    reply = events[-1][1]
    assert texts == ["Looking now."]
    assert reply.content == "Looking now."
    assert reply.tool_calls == [{"id": "call_1", "type": "function",
                                 "function": {"name": "get_menu", "arguments": '{"restaurant_id": "R001"}'}}]
