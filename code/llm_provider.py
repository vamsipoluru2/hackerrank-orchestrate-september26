"""
llm_provider.py
----------------

Thin, dependency-free wrapper around the Anthropic Messages API, used only
as a fallback when the extraction cache (``code/cache/*.json``) does not
already have an entry for a given image_id/message_id. The dataset's 16
images and 215 messages are fixed and fully pre-cached (see
``code/cache/image_facts.json`` and ``code/cache/message_facts.json``), so a
normal run of this submission needs no API key at all. This module exists
so the extraction pipeline is genuinely runnable end-to-end against new
evidence too, not just the 16/215 already known.

Design constraints (see AGENTS.md / problem_statement.md):
- Reads the API key from the ``ANTHROPIC_API_KEY`` environment variable
  only. Never hardcoded, never logged.
- No third-party SDK dependency -- uses the standard library
  ``urllib.request`` so the base submission has zero extra pip installs.
- Every call site passes a system prompt that restricts the model to
  extracting structured facts only (see vision_extraction.py and
  message_extraction.py) -- this module has no opinion on prompt content,
  it only transports the request/response and meters token usage.
- Token usage (model, input tokens, output tokens) for every call is
  recorded in-process via `USAGE_LOG` so `code/evaluation/usage_report.md`
  can be generated from a real run.
"""

from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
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


def _post(payload: dict) -> dict:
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
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Anthropic API error {exc.code}: {detail}") from exc


def call_text(
    system_prompt: str, user_text: str, purpose: str, model: str = DEFAULT_MODEL,
    max_tokens: int = 512,
) -> str:
    """Text-only extraction call (used for messages). Returns the raw text
    of the model's reply (expected to be a single JSON object/array)."""
    payload = {
        "model": model,
        "max_tokens": max_tokens,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_text}],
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
