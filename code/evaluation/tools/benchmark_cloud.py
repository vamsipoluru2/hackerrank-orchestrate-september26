"""Free-tier cloud clients for the synthetic purchase planner benchmark."""
import http.client
import json

from llm_provider import USAGE_LOG, UsageRecord
from purchase_planner import choice_prompt


MODELS = {
    "groq": {"openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"},
    "gemini": {"gemini-3.5-flash-lite", "gemini-3.1-flash-lite"},
}
KEY_NAMES = {
    "groq": ("GROQ_API_KEY",),
    "gemini": ("GEMINI_API_KEY", "GOOGLE_API_KEY"),
}
# Space requests conservatively on the confirmed free plans.
INTERVAL = {"groq": 2.25, "gemini": 6.2}


class ProviderStatus(RuntimeError):
    def __init__(self, status):
        self.status = status
        super().__init__(f"Provider returned HTTP {status}")


def load_keys(path, providers):
    required_names = {name for provider in providers for name in KEY_NAMES[provider]}
    values = {}
    for row in path.read_text(encoding="utf-8-sig").splitlines():
        name, equals, value = row.partition("=")
        name = name.strip()
        if not equals or name not in required_names:
            continue
        if name in values:
            raise ValueError(f"Duplicate credential entry for {name}")
        value = value.strip()
        if len(value) > 1 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1].strip()
        if not value or any(char.isspace() for char in value):
            raise ValueError(f"Missing or malformed credential entry for {name}")
        values[name] = value
    keys = {}
    for provider in providers:
        candidates = {values[name] for name in KEY_NAMES[provider] if name in values}
        if len(candidates) != 1:
            raise ValueError(f"Set one credential for {provider} in the keys file")
        keys[provider] = candidates.pop()
    return keys


def post_json(host, path, headers, payload):
    connection = http.client.HTTPSConnection(host, timeout=25)
    try:
        connection.request("POST", path, json.dumps(payload),
                           {"Content-Type": "application/json", **headers})
        response = connection.getresponse()
        if response.status != 200:
            raise ProviderStatus(response.status)
        return json.loads(response.read(128_000))
    finally:
        connection.close()


def request_free_choice(goal, options, provider, model, key):
    if model not in MODELS[provider]:
        raise ValueError("Model is outside the verified free-tier comparison set")
    system, user = choice_prompt(goal, options)
    if provider == "groq":
        payload = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "temperature": 0,
            "max_completion_tokens": 256,
        }
        if model.startswith("openai/gpt-oss-"):
            payload.update(reasoning_effort="low", include_reasoning=False)
        else:
            payload["reasoning_effort"] = "none"
        result = post_json("api.groq.com", "/openai/v1/chat/completions",
                           {"Authorization": f"Bearer {key}"}, payload)
        usage = result.get("usage", {})
        text = result["choices"][0]["message"].get("content")
        input_tokens, output_tokens = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
    else:
        payload = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {
                "temperature": 0, "maxOutputTokens": 256,
                "thinkingConfig": {"thinkingLevel": "MINIMAL"},
            },
        }
        result = post_json("generativelanguage.googleapis.com", f"/v1beta/models/{model}:generateContent",
                           {"x-goog-api-key": key}, payload)
        usage = result.get("usageMetadata", {})
        candidates = result.get("candidates") or []
        parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
        text = "".join(part.get("text", "") for part in parts if not part.get("thought"))
        input_tokens = usage.get("promptTokenCount", 0)
        output_tokens = usage.get("candidatesTokenCount", 0) + usage.get("thoughtsTokenCount", 0)
    if usage:
        USAGE_LOG.append(UsageRecord("purchase_planning", model, input_tokens, output_tokens))
    return text
