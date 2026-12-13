import json

import httpx
import pytest

from veritas.extraction import ClaudeClient, LLMError
from veritas.extraction.llm import parse_json_object


def _reply(text, stop_reason="end_turn"):
    return httpx.Response(
        200, json={"content": [{"type": "text", "text": text}], "stop_reason": stop_reason}
    )


def _client(handler):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return ClaudeClient("k", model="test-model", client=http)


def test_parse_json_object_variants():
    assert parse_json_object('{"a": 1}') == {"a": 1}
    assert parse_json_object('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json_object('Here you go: {"a": {"b": 2}} Hope it helps') == {"a": {"b": 2}}
    for bad in ("no json here", "[1, 2]", "{broken"):
        with pytest.raises(ValueError):
            parse_json_object(bad)


def test_sends_expected_request_and_parses_reply():
    seen = {}

    def handler(request):
        seen["headers"] = request.headers
        seen["body"] = json.loads(request.content)
        return _reply('{"ok": true}')

    assert _client(handler).complete_json("SYS", "USER") == {"ok": True}
    assert seen["headers"]["x-api-key"] == "k"
    assert seen["headers"]["anthropic-version"] == "2023-06-01"
    assert seen["body"]["model"] == "test-model"
    assert seen["body"]["system"] == "SYS"
    assert seen["body"]["messages"] == [{"role": "user", "content": "USER"}]


def test_retries_once_when_reply_is_not_json():
    calls = []

    def handler(request):
        calls.append(json.loads(request.content)["messages"])
        return _reply("sorry, not json" if len(calls) == 1 else '{"ok": 1}')

    assert _client(handler).complete_json("s", "u") == {"ok": 1}
    assert len(calls) == 2
    assert calls[1][-1]["content"].startswith("That was not valid JSON")


def test_gives_up_after_second_bad_reply():
    with pytest.raises(LLMError, match="valid JSON"):
        _client(lambda r: _reply("still not json")).complete_json("s", "u")


def test_http_errors_and_truncation_are_llm_errors():
    with pytest.raises(LLMError, match="401"):
        _client(lambda r: httpx.Response(401, text="bad key")).complete_json("s", "u")
    with pytest.raises(LLMError, match="cut off"):
        _client(lambda r: _reply('{"a":', stop_reason="max_tokens")).complete_json("s", "u")


def test_missing_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(LLMError, match="ANTHROPIC_API_KEY"):
        ClaudeClient()
