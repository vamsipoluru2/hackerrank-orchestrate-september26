"""Independent cash replay and recommendation checks. Standard library only."""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, ROUND_FLOOR
from itertools import combinations


HORIZON = 90
CENT = Decimal("0.01")
ZERO = Decimal(0)
STATUSES = {
    "affordable_now": {"full_payment"},
    "affordable_later": {"wait"},
    "affordable_with_plan": {"full_payment", "partial_payment", "installments"},
    "not_affordable": {"not_recommended"},
}


def decimal(value):
    if not isinstance(value, (str, int, Decimal)) or isinstance(value, bool):
        raise ValueError("Money must be expressed as a decimal, never a float.")
    result = Decimal(value)
    if not result.is_finite():
        raise ValueError("Money must be finite.")
    return result


def as_day(value):
    if isinstance(value, date):
        return value
    day = date.fromisoformat(value)
    if day.isoformat() != value:
        raise ValueError("Dates use YYYY-MM-DD.")
    return day


def amount_text(value):
    return format(decimal(value).quantize(CENT), ".2f")


@dataclass(frozen=True)
class Terms:
    start: date
    deadline: date
    currency: str
    opening: Decimal
    reserve: Decimal
    price: Decimal
    methods: frozenset
    allows_partial: bool = False
    max_installment_months: int | None = None
    net_same_day: bool = False

    def __post_init__(self):
        if self.reserve < ZERO or self.price <= ZERO:
            raise ValueError("Reserve must be nonnegative and price positive.")
        if self.deadline < self.start:
            raise ValueError("The deadline must not precede the request.")

    @property
    def end(self):
        return self.start + timedelta(days=HORIZON)


@dataclass(frozen=True)
class Flow:
    day: date
    amount: Decimal
    change_anchor: str | None = None
    rate: Decimal = Decimal(1)


def csv_terms(profile, request):
    return Terms(
        as_day(request["request_date"]), as_day(request["desired_completion_date"]),
        profile["home_currency"], decimal(profile["current_available_balance"]),
        decimal(profile["minimum_balance_to_keep"]), decimal(request["requested_amount"]),
        frozenset(profile["payment_methods_user_will_consider"].split("|")) - {""},
        str(request["allows_partial_payment"]).lower() == "true",
        int(profile["max_installment_months"]) if profile.get("max_installment_months") else None,
    )


def structured_terms(snapshot):
    profile, purchase = snapshot["profile"], snapshot["purchase"]
    return Terms(
        as_day(purchase["request_date"]), as_day(purchase["desired_completion_date"]),
        profile["home_currency"], decimal(profile["current_available_balance"]),
        decimal(profile["minimum_balance_to_keep"]), decimal(purchase["requested_amount"]),
        frozenset({"full_payment"}),
        net_same_day=snapshot["coverage"].get("same_day_cash_flow_ordering") == "daily_netting_confirmed",
    )


def case_terms(visible):
    if visible["entry_point"] == "structured":
        terms = structured_terms(visible["snapshot"])
    else:
        terms = csv_terms(visible["profile"], visible["purchase"])
    if terms.opening < ZERO:
        raise ValueError("Supplied opening balance must be nonnegative.")
    return terms


def reference_flows(terms, reference):
    """Resolve explicitly classified fixture evidence into home-currency cash.

    Evidence conflicts are authored scenario facts. Realized entries are
    future observations for grading only and never become prediction inputs.
    """
    entries = [(row, False) for row in reference["contractual_events"]]
    entries.extend((row, True) for row in reference.get("realized_events", ()))
    ids, flows = set(), []
    for row, realized in entries:
        identity = row["id"]
        if identity in ids:
            raise ValueError(f"Duplicate reference cash identity {identity}")
        ids.add(identity)
        day, value = as_day(row["date"]), decimal(row["amount"])
        direction, state = row["direction"], row["cash_state"]
        if (value <= ZERO or direction not in {"credit", "debit", "non_cash"}
                or state not in {"settled", "pending", "scheduled", "cancelled", "failed", "unrealized"}):
            raise ValueError(f"Invalid cash evidence {identity}")
        if (row.get("included_in_opening_balance") or row.get("excluded_reason") or direction == "non_cash"
                or state in {"cancelled", "failed", "unrealized"} or day > terms.end):
            continue
        if realized:
            if not (state == "settled" and day > terms.start and row["confirmed"]):
                raise ValueError(f"Realized flow must be a later settled observation: {identity}")
        elif direction == "credit":
            if (state != "scheduled" or day <= terms.start or not row["confirmed"]
                    or row.get("income_kind") not in {"salary", "approved_invoice"}):
                continue
        elif state == "settled":
            # Historical spending is already included in the stated balance.
            continue
        rate = decimal(row.get("rate_to_home", "1"))
        if rate <= ZERO or (row.get("currency", terms.currency) != terms.currency and "rate_to_home" not in row):
            raise ValueError(f"A fixed dated conversion is required for {identity}")
        signed = value * rate * (-1 if direction == "debit" else 1)
        flows.append(Flow(max(day, terms.start), signed, row.get("change_anchor"), rate))
    return tuple(flows)


def payment(day, amount):
    return {"date": as_day(day).isoformat(), "amount": amount_text(amount)}


def read_payments(schedule):
    return tuple((as_day(entry["date"]), decimal(entry["amount"])) for entry in schedule)


def debit_after_change(flow, changes):
    action = changes.get(flow.change_anchor)
    if flow.amount >= ZERO or action is None:
        return flow.amount
    if action["action"] == "stop":
        return ZERO
    return max(flow.amount, -decimal(action["new_amount"]) * flow.rate)


def replay(terms, flows, schedule=(), changes=()):
    """Replay opening cash, daily debits, credits, then purchase payments."""
    change_map = {change["event_id"]: change for change in changes}
    debits, credits, payments = defaultdict(Decimal), defaultdict(Decimal), defaultdict(Decimal)
    for flow in flows:
        if not terms.start <= flow.day <= terms.end:
            raise ValueError("Cash flow is outside the horizon.")
        amount = debit_after_change(flow, change_map)
        (debits if amount < ZERO else credits)[flow.day] += amount
    for day, amount in schedule:
        if amount <= ZERO or not terms.start <= day <= terms.end:
            raise ValueError("Invalid dated payment.")
        payments[day] += amount

    balance = lowest = terms.opening
    trace = []
    for day in sorted(debits.keys() | credits.keys() | payments.keys() | {terms.start, terms.end}):
        balance += debits[day]
        pre_credit = balance
        if not terms.net_same_day:
            lowest = min(lowest, balance)
        balance += credits[day]
        balance -= payments[day]
        lowest = min(lowest, balance)
        trace.append((day, pre_credit, balance))
    return lowest, trace


def safe_amount(terms, lowest):
    return max(ZERO, min(terms.price, lowest - terms.reserve)).quantize(CENT, rounding=ROUND_FLOOR)


def capacity(terms, flows):
    lowest, trace = replay(terms, flows)
    safe_now = safe_amount(terms, lowest)
    earliest = None
    if lowest >= terms.reserve:
        # A straightforward day-by-day search avoids depending on the
        # production implementation's checkpoint and suffix optimizations.
        for offset in range(HORIZON + 1):
            day = terms.start + timedelta(days=offset)
            if replay(terms, flows, ((day, terms.price),))[0] >= terms.reserve:
                earliest = day
                break
    return safe_now, earliest, trace


def acceptable_offer(terms, offer):
    """Return the exact supplied schedule if it can fund this purchase."""
    if offer["payment_method"] != "installments" or terms.max_installment_months is None:
        return ()
    count = int(offer["number_of_payments"])
    frequency = int(offer["payment_frequency_days"] or 0)
    amount = decimal(offer["payment_amount"])
    if count <= 0 or frequency <= 0 or amount <= ZERO or not offer["first_payment_date"]:
        return ()
    span = (count - 1) * frequency
    if span > 30 * terms.max_installment_months:
        return ()
    total = decimal(offer["total_payable_amount"])
    fee = decimal(offer["financing_fee"])
    # The published offer can display a rounded equal payment. Preserve
    # the supplied installment amounts and allow at most half a cent of
    # rounding per payment when comparing their sum with the offer total.
    if fee < ZERO or total - fee != terms.price or abs(count * amount - total) > count * CENT / 2:
        return ()
    first = as_day(offer["first_payment_date"])
    return tuple((first + timedelta(days=i * frequency), amount) for i in range(count))


def change_issues(changes, rules):
    if len(changes) > 3 or len({c["event_id"] for c in changes}) != len(changes):
        return ["too_many_or_conflicting_changes"]
    issues = []
    for action in changes:
        rule = rules.get(action["event_id"])
        kind = action["action"]
        if not rule or not rule["recurring"] or rule["protected"] or kind not in rule["allowed"]:
            issues.append("ineligible_spending_change")
        elif kind == "reduce_to":
            proposed = decimal(action["new_amount"])
            if not ZERO <= decimal(rule["minimum"]) <= proposed < decimal(rule["original"]):
                issues.append("invalid_reduced_amount")
    return sorted(set(issues))


def _change_sets(rules):
    choices = []
    for anchor, rule in sorted(rules.items()):
        for action in rule["allowed"]:
            candidate = {"action": action, "event_id": anchor}
            if action == "reduce_to":
                candidate["new_amount"] = rule["minimum"]
            if not change_issues((candidate,), rules):
                choices.append(candidate)
    yield ()
    for n in range(1, min(3, len(choices)) + 1):
        for changes in combinations(choices, n):
            if not change_issues(changes, rules):
                yield changes


def recommendation(status, method, schedule=(), changes=()):
    return {
        "affordability_status": status,
        "recommended_payment_method": method,
        "payment_plan": [payment(day, amount) for day, amount in schedule],
        "spending_changes_needed": list(changes),
    }


def preferred_plans(terms, flows, safe, earliest, offers, rules):
    """Enumerate feasible plans and retain equally ranked distinct outputs."""
    candidates = []

    def record(status, method, schedule, *, can_change=False, offer_id=""):
        if (not schedule or schedule[0][0] < terms.start
                or schedule[-1][0] > min(terms.deadline, terms.end)):
            return
        safe_change_sets = []
        for changes in _change_sets(rules) if can_change else [()]:
            keys = frozenset((c["action"], c["event_id"]) for c in changes)
            if any(previous <= keys for previous in safe_change_sets):
                continue
            if replay(terms, flows, schedule, changes)[0] < terms.reserve:
                continue
            safe_change_sets.append(keys)
            score = (bool(changes), sum(value for _, value in schedule), schedule[0][0], len(schedule), offer_id)
            label = "affordable_with_plan" if changes else status
            candidates.append((score, recommendation(label, method, schedule, changes)))

    if "full_payment" in terms.methods:
        record("affordable_now", "full_payment", ((terms.start, terms.price),), can_change=True)
        if earliest and earliest > terms.start:
            record("affordable_later", "wait", ((earliest, terms.price),))
    if terms.allows_partial and "partial_payment" in terms.methods and ZERO < safe < terms.price and earliest:
        record("affordable_with_plan", "partial_payment", ((terms.start, safe), (earliest, terms.price - safe)))
    if "installments" in terms.methods:
        for offer in offers:
            record("affordable_with_plan", "installments", acceptable_offer(terms, offer),
                   can_change=True, offer_id=offer["payment_option_id"])
    if not candidates:
        return [recommendation("not_affordable", "not_recommended")]
    best = min(score for score, _ in candidates)
    chosen = []
    for score, decision in candidates:
        if score == best and decision not in chosen:
            chosen.append(decision)
    return chosen


def validate_plan(terms, flows, prediction, offers, rules, *, capacity_fields=None, assume_emitted_changes=False):
    """Check output shape, reserve safety, deadline and eligibility separately."""
    findings = {"shape": [], "eligibility": [], "deadline_violation": None, "reserve_safe": None}
    status = prediction["affordability_status"]
    method = prediction["recommended_payment_method"]
    changes = prediction["spending_changes_needed"]
    schedule = read_payments(prediction["payment_plan"])
    safe = decimal(prediction["amount_safe_to_pay"])
    earliest = prediction["earliest_date_for_full_payment"]
    earlier = as_day(earliest) if earliest else None
    advisory = (status == "affordable_later" and method == "not_recommended"
                and prediction.get("completes_by_deadline") is False
                and earlier is not None and earlier > terms.deadline and safe < terms.price)
    if not advisory and (status not in STATUSES or method not in STATUSES[status]):
        findings["shape"].append("status_method_inconsistent")
    if not ZERO <= safe <= terms.price or safe != safe.quantize(CENT):
        findings["shape"].append("amount_out_of_bounds_or_precision")
    if earlier and not terms.start <= earlier <= terms.end:
        findings["shape"].append("earliest_date_outside_forecast")
    if status == "affordable_now" and (earlier != terms.start or safe != terms.price):
        findings["shape"].append("affordable_now_inconsistent")
    if status == "affordable_later" and not (earlier and earlier > terms.start):
        findings["shape"].append("affordable_later_inconsistent")
    if bool(schedule) == (method == "not_recommended") or (not schedule and changes):
        findings["shape"].append("unexpected_payment_or_changes")
    if schedule != tuple(sorted(schedule, key=lambda p: p[0])) or any(amount <= ZERO for _, amount in schedule):
        findings["shape"].append("invalid_payment_sequence")
    if any(amount != amount.quantize(CENT) for _, amount in schedule):
        findings["shape"].append("payment_amount_precision")
    if not schedule:
        return findings

    findings["deadline_violation"] = max(day for day, _ in schedule) > terms.deadline
    violations = findings["eligibility"]
    violations.extend(change_issues(changes, rules))
    if ("full_payment" if method == "wait" else method) not in terms.methods:
        violations.append("payment_method_not_permitted")
    if method in {"full_payment", "wait"}:
        due = terms.start if method == "full_payment" else earlier
        if schedule != ((due, terms.price),):
            violations.append("single_payment_date_or_amount_incorrect")
        if method == "wait" and changes:
            violations.append("changes_not_permitted_for_wait")
        if method == "full_payment" and (status == "affordable_with_plan") != bool(changes):
            violations.append("full_payment_changes_inconsistent")
    elif method == "partial_payment":
        correct_safe, correct_earliest = capacity_fields if capacity_fields is not None else (safe, earlier)
        if (not terms.allows_partial or changes or not ZERO < correct_safe < terms.price or not correct_earliest
                or schedule != ((terms.start, correct_safe), (correct_earliest, terms.price - correct_safe))):
            violations.append("partial_payment_contract")
    elif method == "installments":
        if not any(schedule == acceptable_offer(terms, offer) for offer in offers):
            violations.append("no_exact_eligible_installment_offer")
    if any(not terms.start <= day <= terms.end for day, _ in schedule):
        violations.append("payment_outside_forecast")
        return findings
    if any(amount <= ZERO for _, amount in schedule):
        return findings
    # Production replay can measure arithmetic under the assumptions actually
    # emitted. Reference replay never grants an ineligible saving.
    applied = changes if assume_emitted_changes or not change_issues(changes, rules) else ()
    lowest, _ = replay(terms, flows, schedule, applied)
    findings["reserve_safe"] = lowest >= terms.reserve
    findings["minimum_balance_seen"] = format(lowest, "f")
    return findings


def label(case):
    """Derive acceptance labels solely from the specified independent ledger."""
    reference = case["reference"]
    if reference.get("missing_information"):
        return {"outcome": "inputs_incomplete", "missing_information": reference["missing_information"],
                "balance_trace": None}
    visible = case["visible"]
    terms = case_terms(visible)
    flows = reference_flows(terms, reference)
    safe, earliest, trace = capacity(terms, flows)
    return {
        "outcome": "completed",
        "amount_safe_to_pay": amount_text(safe),
        "earliest_date_for_full_payment": earliest.isoformat() if earliest else None,
        "acceptable_recommendations": preferred_plans(
            terms, flows, safe, earliest, visible.get("payment_options", ()), reference.get("change_rules", {})),
        # Use raw exact Decimal strings here so FX fractions remain visible.
        "balance_trace": [[day.isoformat(), format(pre, "f"), format(close, "f")] for day, pre, close in trace],
    }
