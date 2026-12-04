"""Model selection over verified, read-only purchase timing options."""
import json
import os

import llm_provider


GOAL_ORDER = {
    "earliest": ("earliest", "deadline", "defer"),
    "flexibility": ("deadline", "earliest", "defer"),
    "defer": ("defer",),
}
PROMPT = """Follow goal_order from left to right for the selected goal.
Choose the first ID in that order that appears in options with by_deadline true.
The verified dates and eligibility are fixed. Return only JSON: {"choice":"ID"}."""


def choose_plan(goal, options, *, mode):
    ids = {option["id"] for option in options if option["by_deadline"]}
    preferred = next((item for item in GOAL_ORDER[goal] if item in ids), "defer")
    if mode == "offline":
        return validate_choice({"choice": preferred}, options, "offline")
    if mode != "live":
        raise ValueError("Unknown planner mode")
    raw = request_choice(goal, options, provider=os.environ.get("PLANNER_PROVIDER", "anthropic"),
                         model=os.environ.get("PLANNER_MODEL", llm_provider.DEFAULT_MODEL),
                         origin=os.environ.get("PLANNER_LOCAL_URL", "http://127.0.0.1:8081"))
    selected = validate_choice(decode_choice(raw), options, "llm")
    if selected["choice"] != preferred:
        raise ValueError("Planner option does not match the selected goal")
    return selected


def choice_prompt(goal, options):
    order = GOAL_ORDER[goal]
    rank = {choice: index for index, choice in enumerate(order)}
    ranked = sorted(options, key=lambda option: rank.get(option["id"], len(order)))
    user_text = json.dumps({"goal": goal, "goal_order": order, "options": ranked}, separators=(",", ":"))
    return PROMPT, user_text


def request_choice(goal, options, *, provider, model, origin=None, timeout=7):
    system_prompt, user_text = choice_prompt(goal, options)
    if provider == "anthropic":
        return llm_provider.call_text(system_prompt, user_text, purpose="purchase_planning", model=model,
                                      max_tokens=96, timeout=timeout)
    if provider == "llama_cpp":
        return llm_provider.call_llama_cpp(system_prompt, user_text, model=model, origin=origin,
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
