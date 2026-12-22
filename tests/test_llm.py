import json

import httpx
import pytest

from app import llm


def reply(status=200, body=None):
    return httpx.Response(status, json=body or {}, request=httpx.Request("POST", "http://x"))


def test_parse_json_tolerates_fences_and_rejects_junk():
    assert llm.parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.parse_json("sorry, no") == {}
    assert llm.parse_json("{broken}") == {}


def test_no_key_and_no_ollama_means_demo(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(llm, "_ollama_has", lambda *a: False)
    assert llm.from_env() is None


def test_groq_key_is_preferred(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "auto")
    monkeypatch.setenv("GROQ_API_KEY", "k")
    assert llm.from_env().provider == "groq"


def test_rate_limit_has_a_plain_message(monkeypatch):
    monkeypatch.setattr(httpx, "post", lambda *a, **k: reply(429))
    with pytest.raises(llm.LLMError, match="free limit"):
        llm.LLM("groq", "m", "http://x").chat([])


def test_ollama_tool_calls_match_openai_shape(monkeypatch):
    body = {"message": {"content": "", "tool_calls": [{"function": {"name": "f", "arguments": {"a": 1}}}]}}
    monkeypatch.setattr(httpx, "post", lambda *a, **k: reply(200, body))
    call = llm.LLM("ollama", "m", "http://x").chat([])["tool_calls"][0]
    assert json.loads(call["function"]["arguments"]) == {"a": 1} and call["id"]
