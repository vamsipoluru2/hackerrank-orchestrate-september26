"""Model selection over verified, read-only purchase timing options."""
import json
import os

import llm_provider


PROMPT = """Choose one listed option for a single full-payment purchase.
The affordability forecast and dates are authoritative. You cannot edit them.
Use the user's stated goal: earliest, maximize flexibility (prefer the deadline),
or defer. Prefer an option that meets the deadline when available. If the only
payment date misses the deadline, defer. If no payment option exists, defer.
Return exactly one JSON object with a single key, choice, set to a listed ID.
Do not add dates, amounts, advice, or text."""


def choose_plan(goal, options, *, mode):
    if mode == "offline":
        # Used in local integration tests only. It makes no model claim.
        ids = {option["id"] for option in options if option["by_deadline"]}
        preference = {"earliest": ("earliest", "deadline"),
                      "flexibility": ("deadline", "earliest"), "defer": ()}[goal]
        selected = next((item for item in preference if item in ids), "defer")
        return validate_choice({"choice": selected}, options, "offline")
    if mode != "live":
        raise ValueError("Unknown planner mode")
    raw = request_choice(goal, options, provider=os.environ.get("PLANNER_PROVIDER", "anthropic"),
                         model=os.environ.get("PLANNER_MODEL", llm_provider.DEFAULT_MODEL),
                         origin=os.environ.get("PLANNER_LOCAL_URL", "http://127.0.0.1:8081"))
    return validate_choice(decode_choice(raw), options, "llm")


def request_choice(goal, options, *, provider, model, origin=None, timeout=7):
    user_text = json.dumps({"goal": goal, "options": options}, separators=(",", ":"))
    if provider == "anthropic":
        return llm_provider.call_text(PROMPT, user_text, purpose="purchase_planning", model=model,
                                      max_tokens=96, timeout=timeout)
    if provider == "llama_cpp":
        return llm_provider.call_llama_cpp(PROMPT, user_text, model=model, origin=origin,
                                           max_tokens=96, timeout=timeout)
    raise ValueError("PLANNER_PROVIDER must be anthropic or llama_cpp.")


def decode_choice(raw):
    def unique_object(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate planner field")
        return result
    return json.loads(raw, object_pairs_hook=unique_object)


def validate_choice(reply, options, source):
    if not isinstance(reply, dict) or set(reply) != {"choice"}:
        raise ValueError("Invalid planner response")
    choice = reply["choice"]
    selected = next((option for option in options if option["id"] == choice), None)
    if selected is None or not selected["by_deadline"]:
        raise ValueError("Unverified planner option")
    if source not in {"llm", "offline"}:
        raise ValueError("Invalid planner source")
    return {"choice": choice, "payment_date": selected["date"], "source": source}
