"""Save Phase 4D grocery inputs, forecast checkpoints and independent outcomes."""

import argparse
import json
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from events import VARIABLE_HISTORY_WEEKS
from evaluation.phase4a.build_fixtures import load_split
from evaluation.phase4c.trace import trace


def evidence(case):
    result = trace(case)
    visible = case["visible"]
    start = date.fromisoformat(visible["purchase"]["request_date"])
    receipts = []
    weekly = defaultdict(Decimal)
    for event in visible["events"]:
        day = date.fromisoformat(event["settlement_date"])
        days_ago = (start - day).days
        if event["category"] == "groceries" and event["status"] == "settled" and 0 <= days_ago < 7 * VARIABLE_HISTORY_WEEKS:
            receipts.append(event)
            weekly[days_ago // 7] += Decimal(event["amount"])
    result["grocery_observation_window"] = {
        "start_inclusive": (start - timedelta(days=7 * VARIABLE_HISTORY_WEEKS - 1)).isoformat(),
        "end_inclusive": start.isoformat(),
        "receipts": receipts,
        "observed_receipts": len(receipts),
        "observed_week_totals": {week: weekly[week] for week in sorted(weekly)},
        "unobserved_weeks": [week for week in range(VARIABLE_HISTORY_WEEKS) if week not in weekly],
        "known_future_groceries": [event for event in visible["events"] if (
            event["category"] == "groceries" and event["status"] in {"scheduled", "pending"}
        )],
    }
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    target = parser.parse_args().output
    cases = [case for case in load_split("development") if case["id"].startswith("D02-")]
    rows = [evidence(case) for case in cases]
    with target.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(rows, handle, indent=2, default=str)
        handle.write("\n")


if __name__ == "__main__":
    main()
