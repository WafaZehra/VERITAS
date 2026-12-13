import json

import httpx
import pytest

from veritas.extraction import LLMError, OpenAICompatClient, make_llm_client
from veritas.extraction.llm import ClaudeClient


def _ok(text, finish="stop"):
    return httpx.Response(
        200, json={"choices": [{"message": {"content": text}, "finish_reason": finish}]}
    )


def _client(handler, **kw):
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return OpenAICompatClient("key", base_url="https://x.test/v1/", model="m1", client=http, **kw)


def test_request_shape_and_parse():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return _ok('{"a": 1}')

    assert _client(handler).complete_json("SYS", "USER") == {"a": 1}
    assert seen["url"] == "https://x.test/v1/chat/completions"
    assert seen["auth"] == "Bearer key"
    assert seen["body"]["model"] == "m1"
    assert seen["body"]["response_format"] == {"type": "json_object"}
    assert seen["body"]["messages"][0] == {"role": "system", "content": "SYS"}


def test_falls_back_when_json_mode_is_rejected():
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if "response_format" in body:
            return httpx.Response(400, text="unsupported")
        return _ok('```json\n{"ok": true}\n```')

    assert _client(handler).complete_json("s", "u") == {"ok": True}
    assert len(bodies) == 2 and "response_format" not in bodies[1]


def test_retry_bad_json_then_errors():
    replies = iter(["nope", '{"ok": 1}'])
    assert _client(lambda r: _ok(next(replies))).complete_json("s", "u") == {"ok": 1}
    with pytest.raises(LLMError, match="valid JSON"):
        _client(lambda r: _ok("still nope")).complete_json("s", "u")


def test_http_errors_truncation_and_odd_shapes():
    with pytest.raises(LLMError, match="429"):
        _client(lambda r: httpx.Response(429, text="rate limited")).complete_json("s", "u")
    with pytest.raises(LLMError, match="cut off"):
        _client(lambda r: _ok('{"a":', finish="length")).complete_json("s", "u")
    with pytest.raises(LLMError, match="unexpected"):
        _client(lambda r: httpx.Response(200, json={"oops": 1})).complete_json("s", "u")


def test_factory_picks_provider_from_environment():
    gem = make_llm_client({"GEMINI_API_KEY": "g", "VERITAS_LLM_MODEL": "some-model"})
    assert isinstance(gem, OpenAICompatClient) and gem.name == "some-model"
    assert "generativelanguage.googleapis.com" in gem._url
    groq = make_llm_client(
        {"VERITAS_LLM_PROVIDER": "groq", "GROQ_API_KEY": "k", "VERITAS_LLM_MODEL": "m"}
    )
    assert "api.groq.com" in groq._url
    ollama = make_llm_client({"VERITAS_LLM_PROVIDER": "ollama", "VERITAS_LLM_MODEL": "llama"})
    assert "localhost:11434" in ollama._url and "authorization" not in ollama._headers
    claude = make_llm_client({"ANTHROPIC_API_KEY": "a"})
    assert isinstance(claude, ClaudeClient)


def test_factory_errors_are_clear():
    with pytest.raises(LLMError, match="no LLM configured"):
        make_llm_client({})
    with pytest.raises(LLMError, match="VERITAS_LLM_MODEL"):
        make_llm_client({"GEMINI_API_KEY": "g"})
    with pytest.raises(LLMError, match="GROQ_API_KEY"):
        make_llm_client({"VERITAS_LLM_PROVIDER": "groq", "VERITAS_LLM_MODEL": "m"})
    with pytest.raises(LLMError, match="unknown"):
        make_llm_client({"VERITAS_LLM_PROVIDER": "bing", "VERITAS_LLM_MODEL": "m"})
