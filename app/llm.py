"""Small client for free LLM providers: Groq, local Ollama, or any OpenAI-compatible server."""
import json
import os
import re
from dataclasses import dataclass

import httpx


class LLMError(Exception):
    """A failure worth showing to the user in plain words."""


@dataclass
class LLM:
    provider: str
    model: str
    base_url: str
    api_key: str = ""

    def chat(self, messages, tools=None, json_mode=False, temperature=0.4) -> dict:
        """Return the assistant message: {"role", "content", optional "tool_calls"}."""
        if self.provider == "ollama":
            return self._ollama(messages, tools, json_mode, temperature)
        return self._openai(messages, tools, json_mode, temperature)

    def _post(self, url, body):
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            r = httpx.post(url, json=body, headers=headers, timeout=300)
        except httpx.HTTPError as e:
            raise LLMError(f"Could not reach {self.provider}: {type(e).__name__}") from e
        if r.status_code == 401:
            raise LLMError(f"{self.provider} rejected the API key.")
        if r.status_code == 429:
            raise LLMError(f"{self.provider} free limit reached. Wait a little and try again.")
        if r.status_code >= 400:
            raise LLMError(f"{self.provider} returned an error ({r.status_code}): {r.text[:200]}")
        try:
            return r.json()
        except ValueError as e:
            raise LLMError(f"{self.provider} sent an unreadable response.") from e

    def _openai(self, messages, tools, json_mode, temperature):
        body = {"model": self.model, "messages": messages, "temperature": temperature}
        if tools:
            body["tools"] = tools
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if "gpt-oss" in self.model:
            body["reasoning_effort"] = "low"
        data = self._post(f"{self.base_url}/chat/completions", body)
        try:
            msg = data["choices"][0]["message"]
        except (KeyError, IndexError, TypeError) as e:
            raise LLMError(f"{self.provider} sent an unexpected response.") from e
        out = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("tool_calls"):
            out["tool_calls"] = msg["tool_calls"]
        return out

    def _ollama(self, messages, tools, json_mode, temperature):
        # The native endpoint lets us cap context size, which keeps small laptops usable.
        converted = []
        for m in messages:
            m = dict(m)
            if m.get("tool_calls"):
                m["tool_calls"] = [
                    {"function": {"name": c["function"]["name"],
                                  "arguments": parse_json(c["function"]["arguments"])}}
                    for c in m["tool_calls"]]
            converted.append(m)
        body = {"model": self.model, "messages": converted, "stream": False, "think": False,
                "options": {"num_ctx": 8192, "temperature": temperature}}
        if tools:
            body["tools"] = tools
        if json_mode:
            body["format"] = "json"
        msg = self._post(f"{self.base_url}/api/chat", body).get("message") or {}
        out = {"role": "assistant", "content": msg.get("content") or ""}
        if msg.get("tool_calls"):
            out["tool_calls"] = [
                {"id": f"call_{len(messages)}_{i}", "type": "function",
                 "function": {"name": c["function"]["name"],
                              "arguments": json.dumps(c["function"].get("arguments") or {})}}
                for i, c in enumerate(msg["tool_calls"])]
        return out


def parse_json(text) -> dict:
    """Read a JSON object from model output, tolerating code fences and stray prose."""
    if isinstance(text, dict):
        return text
    match = re.search(r"\{.*\}", text or "", re.S)
    try:
        value = json.loads(match.group(0)) if match else {}
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _ollama_has(url, model) -> bool:
    try:
        tags = httpx.get(f"{url}/api/tags", timeout=2).json()
        return model in {m["name"] for m in tags.get("models", [])}
    except (httpx.HTTPError, ValueError, KeyError):
        return False


def from_env() -> LLM | None:
    """Pick a provider. None means demo mode."""
    env = lambda k, d="": os.getenv(k) or d
    choice = env("LLM_PROVIDER", "auto").lower()
    if choice not in {"auto", "groq", "ollama", "custom", "demo"}:
        raise LLMError(f"Unknown LLM_PROVIDER '{choice}'.")
    groq = LLM("groq", env("GROQ_MODEL", "openai/gpt-oss-120b"),
               "https://api.groq.com/openai/v1", env("GROQ_API_KEY"))
    local = LLM("ollama", env("OLLAMA_MODEL", "qwen3.5:4b"),
                env("OLLAMA_URL", "http://localhost:11434").rstrip("/"))
    if choice == "custom":
        return LLM("custom", env("LLM_MODEL"), env("LLM_BASE_URL").rstrip("/"), env("LLM_API_KEY"))
    if choice == "groq" or (choice == "auto" and groq.api_key):
        return groq
    if choice == "ollama" or (choice == "auto" and _ollama_has(local.base_url, local.model)):
        return local
    return None
