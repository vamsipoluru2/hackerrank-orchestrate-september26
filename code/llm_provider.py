"""
llm_provider.py
----------------

Standard-library clients for Anthropic and a local llama.cpp server.
The CSV engine uses Anthropic for uncached evidence and the submitted dataset
has pre-cached evidence. The website's optional live planner can use either
client with verified payment date options. Anthropic credentials come from
``ANTHROPIC_API_KEY``. Successful calls record token usage in ``USAGE_LOG``.
"""

from __future__ import annotations

import base64
import http.client
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit
from dataclasses import dataclass, field
from typing import List, Optional

ANTHROPIC_API_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_API_VERSION = "2023-06-01"
DEFAULT_MODEL = "claude-haiku-4-5-20251001"


@dataclass
class UsageRecord:
    purpose: str  # "image_extraction" | "message_extraction" | ...
    model: str
    input_tokens: int
    output_tokens: int


USAGE_LOG: List[UsageRecord] = []


class LlmNotConfigured(RuntimeError):
    """Raised when a live call is attempted but no API key is configured.
    Callers should catch this and fall back to a conservative default
    (e.g. leave a blank-amount event unresolved) rather than crash."""


def is_configured() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def _post(payload: dict, *, timeout: float = 60) -> dict:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise LlmNotConfigured("ANTHROPIC_API_KEY is not set")
    req = urllib.request.Request(
        ANTHROPIC_API_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "content-type": "application/json",
            "x-api-key": api_key,
            "anthropic-version": ANTHROPIC_API_VERSION,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"Anthropic API returned HTTP {exc.code}.") from None


def call_text(
    system_prompt: str, user_text: str, purpose: str, model: str = DEFAULT_MODEL,
    max_tokens: int = 512,
    *, timeout: float = 60,
) -> str:
    """Return the raw text from an Anthropic message."""
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_text}],
    }
    if purpose == "purchase_planning":
        payload["temperature"] = 0
    result = _post(payload) if timeout == 60 else _post(payload, timeout=timeout)
    usage = result.get("usage", {})
    USAGE_LOG.append(UsageRecord(
        purpose=purpose, model=model,
        input_tokens=usage.get("input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
    ))
    parts = result.get("content", [])
    return "".join(p.get("text", "") for p in parts if p.get("type") == "text")


def call_llama_cpp(system_prompt, user_text, *, model, origin, timeout, max_tokens):
    address = urlsplit(origin)
    if (address.scheme != "http" or address.hostname not in {"127.0.0.1", "::1", "host.docker.internal"}
            or address.username is not None or address.path not in {"", "/"} or "?" in origin or "#" in origin):
        raise ValueError(
            "PLANNER_LOCAL_URL must be an HTTP origin on 127.0.0.1, [::1], or "
            "host.docker.internal without credentials, an extra path, a query, or a fragment."
        )
    payload = json.dumps({
        "model": model, "temperature": 0, "max_tokens": max_tokens, "cache_prompt": False,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_text},
        ],
    })
    connection = http.client.HTTPConnection(address.hostname, address.port, timeout=timeout)
    try:
        connection.request("POST", "/v1/chat/completions", payload, {"Content-Type": "application/json"})
        response = connection.getresponse()
        if response.status != 200:
            raise RuntimeError(f"Local planner returned HTTP {response.status}.")
        result = json.loads(response.read(65536))
    finally:
        connection.close()
    if result.get("model") != model:
        raise RuntimeError("Local planner model does not match the configured alias.")
    usage = result["usage"]
    USAGE_LOG.append(UsageRecord("purchase_planning", model, usage["prompt_tokens"], usage["completion_tokens"]))
    return result["choices"][0]["message"]["content"]


def call_vision(
    system_prompt: str, user_text: str, image_path: str, purpose: str,
    model: str = DEFAULT_MODEL, max_tokens: int = 512,
) -> str:
    """Image + text extraction call (used for the 16 receipts/payslips)."""
    with open(image_path, "rb") as fh:
        image_b64 = base64.standard_b64encode(fh.read()).decode("ascii")
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system_prompt,
        "messages": [{
            "role": "user",
            "content": [
                {"type": "image", "source": {
                    "type": "base64", "media_type": "image/png", "data": image_b64,
                }},
                {"type": "text", "text": user_text},
            ],
        }],
    }
    result = _post(payload)
    usage = result.get("usage", {})
    USAGE_LOG.append(UsageRecord(
        purpose=purpose, model=model,
        input_tokens=usage.get("input_tokens", 0),
        output_tokens=usage.get("output_tokens", 0),
    ))
    parts = result.get("content", [])
    return "".join(p.get("text", "") for p in parts if p.get("type") == "text")
