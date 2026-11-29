"""
plans.py
--------

Deterministic candidate-plan generation, safety filtering, and ranking.

Candidate types (structured data only -- no messages/images/LLM yet):
    full_payment  (today, or later as "wait")
    partial_payment
    installments  (one candidate per supplied payment option)
    not_recommended (fallback)

Spending changes
~~~~~~~~~~~~~~~~
Verified against every sample answer that uses a spending change: the
referenced ``event_id`` is always the most recent *real* historical
occurrence of a detected recurring series (never a synthetic/projected id),
and a ``reduce_to`` amount is always exactly that event's own
``minimum_allowed_amount``. So the search space here is small and concrete:
for each detected regular recurring series whose category the user is
willing to stop/reduce, try stopping it (remove its future projected
occurrences from the forecast) or reducing it (cap every future projected
occurrence at its minimum_allowed_amount), and see whether that is enough to
make an otherwise-unsafe full payment today safe. Only regular named series
are used as spending-change targets (never the aggregate variable-category
projections), matching every example in the data: the changed events are
always subscriptions or a specifically-identified reducible expense with its
own minimum_allowed_amount, never an anonymous "projected groceries" lump.

Ranking
~~~~~~~
Implements the exact 6-level order from problem_statement.md:
    1. Completes the full request by desired_completion_date
    2. Requires no spending changes
    3. Minimizes total amount paid
    4. Starts earlier
    5. Uses fewer payments
    6. Lowest payment_option_id as final tie-breaker

Unexpected-expense / request_type policy
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
``request.request_type`` (e.g. ``emergency_expense``, ``travel``,
``purchase``) is never read anywhere in this module, in ``simulate.py``, or
in the ranking/safety checks. An emergency or travel request is evaluated
through exactly the same 90-day safety check, the same candidate plans, and
the same ranking as any other request -- it does not bypass
``minimum_balance_to_keep``, does not get a relaxed safety margin, and does
not force ``affordable_now``. The only two ways an unusual/unexpected
expense can affect a decision here are the two already handled uniformly by
``events.py`` regardless of category: (a) it is a real ``financial_events``
row (settled/pending/scheduled) -- then it is reserved on its settlement
date like any other cash flow, or (b) it is confirmed via a message/image in
a later phase and turned into a real cash-flow fact by that phase before
reaching this module. A category being "emergency_expense" or a message
merely mentioning a *possible* future expense never manufactures a cash flow
here: nothing invents an expense that isn't backed by an actual ledger row
(or, later, a confirmed message/image fact). See
``code/tests/test_edge_cases.py`` for regression coverage of this policy.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING
from typing import Dict, List, Optional, Tuple

from data_loader import PaymentOption, Profile, Request
from events import CashFlow, RecurringSeries, UserFinancials
from fx import FxConverter
from simulate import (
    Timeline,
    build_timeline,
    is_payment_schedule_safe,
)


@dataclass(frozen=True)
class SpendingChange:
    kind: str  # "stop" | "reduce_to"
    event_id: str
    new_amount: Optional[Decimal] = None  # only for reduce_to, home currency


@dataclass
class Plan:
    method: str  # full_payment | partial_payment | installments | wait | not_recommended
    affordability_status: str
    payments: List[Tuple[date, Decimal]]
    spending_changes: List[SpendingChange]
    payment_option_id: Optional[str] = None
    completes_by_deadline: bool = False

    @property
    def total_paid(self) -> Decimal:
        return sum((amt for _, amt in self.payments), start=Decimal(0))

    @property
    def first_payment_date(self) -> Optional[date]:
        return self.payments[0][0] if self.payments else None

    @property
    def num_payments(self) -> int:
        return len(self.payments)


def _payment_option_rank(option_id: Optional[str]) -> int:
    if option_id is None:
        return 0
    # payment_option_ids look like "payment_option_07" -- extract the number
    # for a numeric tie-break; fall back to a large sentinel if unparsable.
    tail = option_id.rsplit("_", 1)[-1]
    try:
        return int(tail)
    except ValueError:
        return 10**9


def _rank_key(plan: Plan) -> Tuple:
    return (
        0 if plan.completes_by_deadline else 1,
        0 if not plan.spending_changes else 1,
        plan.total_paid,
        plan.first_payment_date or date.max,
        plan.num_payments,
        _payment_option_rank(plan.payment_option_id),
    )


def _apply_changes_to_future_flows(
    future_flows: List[CashFlow], changes: List[SpendingChange], regular_series: List[RecurringSeries],
) -> List[CashFlow]:
    """Remove/cap every future occurrence of each stopped/reduced series --
    both the *projected* occurrences (tagged with reference_event_id) and
    any occurrence that is already a real, future *ledger* row for the same
    series (a scheduled renewal of the same subscription, say). A ledger
    row has no reference_event_id, so it is matched instead by
    (category, description) against the series the change targets -- the
    same join key recurrence detection itself groups by, never a fuzzy
    amount-based guess."""
    stop_ids = {c.event_id for c in changes if c.kind == "stop"}
    reduce_map = {c.event_id: c.new_amount for c in changes if c.kind == "reduce_to"}
    if not stop_ids and not reduce_map:
        return future_flows

    series_by_id = {s.last_occurrence_event_id: s for s in regular_series}
    stop_keys = {
        (series_by_id[eid].category, series_by_id[eid].description)
        for eid in stop_ids if eid in series_by_id
    }
    reduce_keys = {
        (series_by_id[eid].category, series_by_id[eid].description): amt
        for eid, amt in reduce_map.items() if eid in series_by_id
    }

    def _targeted_stop(cf: CashFlow) -> bool:
        if cf.reference_event_id is not None and cf.reference_event_id in stop_ids:
            return True
        return (cf.category, cf.description) in stop_keys

    def _targeted_reduce_amount(cf: CashFlow) -> Optional[Decimal]:
        if cf.reference_event_id is not None and cf.reference_event_id in reduce_map:
            return reduce_map[cf.reference_event_id]
        return reduce_keys.get((cf.category, cf.description))

    out: List[CashFlow] = []
    for cf in future_flows:
        if _targeted_stop(cf):
            continue
        new_home_amount = _targeted_reduce_amount(cf)
        if new_home_amount is not None and -cf.amount > new_home_amount:
            # cf.amount is negative (a debit); cap its magnitude.
            out.append(
                CashFlow(
                    flow_date=cf.flow_date,
                    amount=-new_home_amount,
                    category=cf.category,
                    description=cf.description,
                    event_id=cf.event_id,
                    source=cf.source,
                    flexibility=cf.flexibility,
                    minimum_allowed_amount=cf.minimum_allowed_amount,
                    original_amount=cf.original_amount,
                    original_currency=cf.original_currency,
                    reference_event_id=cf.reference_event_id,
                )
            )
            continue
        out.append(cf)
    return out


def spending_change_ineligibility(profile: Profile, series: RecurringSeries, kind: str) -> Optional[str]:
    if series.category in profile.expense_categories_to_protect:
        return f"category {series.category} is protected"
    if series.direction != "debit":
        return "only recurring expenses can be changed"
    if kind == "stop":
        if series.flexibility not in ("stoppable", "reducible_or_stoppable"):
            return "expense cannot be stopped"
        if series.category not in profile.expense_categories_user_is_willing_to_stop:
            return f"user is not willing to stop category {series.category}"
    elif kind == "reduce_to":
        if series.flexibility not in ("reducible", "reducible_or_stoppable"):
            return "expense cannot be reduced"
        if series.category not in profile.expense_categories_user_is_willing_to_reduce:
            return f"user is not willing to reduce category {series.category}"
        if series.minimum_allowed_amount is None or not 0 <= series.minimum_allowed_amount < series.typical_amount:
            return "expense has no valid reduction minimum"
    else:
        return f"unknown spending change {kind}"
    return None


def minimum_reduced_amount(series: RecurringSeries, profile: Profile, fx: FxConverter, on_date: date) -> Decimal:
    # A displayed reduction must still meet the minimum after conversion to minor units.
    return fx.convert(series.minimum_allowed_amount, series.currency, profile.home_currency,
                      on_date).quantize(Decimal("0.01"), rounding=ROUND_CEILING)


def _candidate_change_actions(
    financials: UserFinancials, fx: FxConverter, as_of_date: date
) -> List[Tuple[SpendingChange, Decimal]]:
    """Return (action, next_occurrence_home_amount_freed) for every legal
    single stop/reduce action, sorted by smallest freed amount first (prefer
    the least disruptive change that still works)."""
    profile = financials.profile
    actions: List[Tuple[SpendingChange, Decimal]] = []
    for s in financials.regular_series:
        can_stop = spending_change_ineligibility(profile, s, "stop") is None
        can_reduce = spending_change_ineligibility(profile, s, "reduce_to") is None
        if not (can_stop or can_reduce):
            continue
        home_amount = fx.convert(s.typical_amount, s.currency, profile.home_currency, as_of_date)
        if can_stop:
            actions.append((SpendingChange("stop", s.last_occurrence_event_id), home_amount))
        if can_reduce:
            new_home = minimum_reduced_amount(s, profile, fx, as_of_date)
            if new_home < home_amount:
                actions.append((SpendingChange("reduce_to", s.last_occurrence_event_id, new_home), home_amount - new_home))
    actions.sort(key=lambda pair: pair[1])
    return actions


def find_minimal_spending_changes(
    financials: UserFinancials,
    fx: FxConverter,
    request: Request,
    timeline: Timeline,
    future_flows: List[CashFlow],
    payments_to_rescue: Optional[List[Tuple[date, Decimal]]] = None,
) -> Optional[List[SpendingChange]]:
    """Search for the smallest set (<=3) of stop/reduce actions that makes
    ``payments_to_rescue`` (default: a single full payment of
    requested_amount today) safe. Returns None if no such combination (up
    to size 3) exists.

    This is used for two candidate types: full_payment today (the schedule
    is a single payment the caller controls), and installments (the
    schedule is fixed by a supplied payment option -- spending changes can
    only ever affect whether that *fixed* schedule is safe against the
    forecast, never its dates/amounts, which must "exactly match a supplied
    payment option" regardless).

    partial_payment and wait are deliberately never passed through here:
    both of their reported numbers (amount_safe_to_pay,
    earliest_date_for_full_payment) are spec-defined as computed "before
    optional spending changes" on the *unmodified* forecast, so there is no
    "partial_payment + spending change" or "wait + spending change" variant
    to search for without silently reporting a plan that used different
    numbers than what the base fields already say -- see plans.py's Ranking
    section and PHASE3_REPORT.md's item 6 for why this was checked and
    rejected rather than implemented.
    """
    if payments_to_rescue is None:
        payments_to_rescue = [(request.request_date, request.requested_amount)]
    candidates = _candidate_change_actions(financials, fx, request.request_date)
    if not candidates:
        return None

    def is_safe_with(actions: List[SpendingChange]) -> bool:
        modified_flows = _apply_changes_to_future_flows(future_flows, actions, financials.regular_series)
        modified_timeline = build_timeline(
            request.request_date,
            timeline.starting_balance,
            timeline.minimum_balance_to_keep,
            modified_flows,
            debits_before_credits=timeline.debits_before_credits,
        )
        return is_payment_schedule_safe(modified_timeline, payments_to_rescue)

    n = len(candidates)
    best: Optional[List[SpendingChange]] = None
    best_total_freed: Optional[Decimal] = None

    for size in (1, 2, 3):
        if size > n:
            break
        found_at_this_size: List[Tuple[List[SpendingChange], Decimal]] = []
        for combo in _combinations(range(n), size):
            actions = [candidates[i][0] for i in combo]
            event_ids = [a.event_id for a in actions]
            if len(set(event_ids)) != len(event_ids):
                continue  # stop and reduce on the same event are mutually exclusive
            if is_safe_with(actions):
                total_freed = sum((candidates[i][1] for i in combo), start=Decimal(0))
                found_at_this_size.append((actions, total_freed))
        if found_at_this_size:
            found_at_this_size.sort(key=lambda pair: pair[1])
            best = found_at_this_size[0][0]
            best_total_freed = found_at_this_size[0][1]
            break
    return best


def _combinations(pool, r):
    from itertools import combinations
    return combinations(pool, r)


def _installment_duration_months(option: PaymentOption) -> Decimal:
    if option.number_of_payments <= 1 or not option.payment_frequency_days:
        return Decimal(0)
    span_days = option.payment_frequency_days * (option.number_of_payments - 1)
    return Decimal(span_days) / Decimal(30)


def generate_candidate_plans(
    request: Request,
    financials: UserFinancials,
    timeline: Timeline,
    future_flows: List[CashFlow],
    payment_options: List[PaymentOption],
    base_amount_safe_to_pay: Decimal,
    base_earliest_full_date: Optional[date],
    fx: FxConverter,
) -> List[Plan]:
    profile = financials.profile
    accepted = profile.payment_methods_user_will_consider
    plans: List[Plan] = []

    completes = lambda d: d is not None and d <= request.desired_completion_date

    # --- full_payment now ---------------------------------------------------
    if "full_payment" in accepted:
        if is_payment_schedule_safe(timeline, [(request.request_date, request.requested_amount)]):
            plans.append(
                Plan(
                    method="full_payment",
                    affordability_status="affordable_now",
                    payments=[(request.request_date, request.requested_amount)],
                    spending_changes=[],
                    completes_by_deadline=completes(request.request_date),
                )
            )
        else:
            changes = find_minimal_spending_changes(
                financials, fx, request, timeline, future_flows,
                [(request.request_date, request.requested_amount)],
            )
            if changes is not None:
                plans.append(
                    Plan(
                        method="full_payment",
                        affordability_status="affordable_with_plan",
                        payments=[(request.request_date, request.requested_amount)],
                        spending_changes=changes,
                        completes_by_deadline=completes(request.request_date),
                    )
                )

        # --- full_payment later (wait) --------------------------------------
        if (base_earliest_full_date is not None and base_earliest_full_date > request.request_date
                and is_payment_schedule_safe(timeline, [(base_earliest_full_date, request.requested_amount)])):
            plans.append(
                Plan(
                    method="wait",
                    affordability_status="affordable_later",
                    payments=[(base_earliest_full_date, request.requested_amount)],
                    spending_changes=[],
                    completes_by_deadline=completes(base_earliest_full_date),
                )
            )

    # --- partial_payment ------------------------------------------------------
    # problem_statement.md is explicit and exact: "The plan must contain
    # exactly two payments: pay amount_safe_to_pay on request_date, then pay
    # the remaining ... on earliest_date_for_full_payment" -- literally the
    # BASE, independent earliest_date_for_full_payment field (computed
    # before optional spending changes, on the unmodified forecast), not a
    # second date re-derived from a forecast that has the first payment
    # deducted from it. Confirmed against the one partial_payment sample
    # (request_19): its second leg date is exactly its
    # earliest_date_for_full_payment value. An earlier version of this
    # function recomputed the second date against an adjusted timeline;
    # that was a real, spec-contradicting bug, fixed here.
    if (
        request.allows_partial_payment
        and "partial_payment" in accepted
        and Decimal(0) < base_amount_safe_to_pay < request.requested_amount
        and base_earliest_full_date is not None
        and base_earliest_full_date <= request.desired_completion_date
    ):
        remaining = request.requested_amount - base_amount_safe_to_pay
        plans.append(
            Plan(
                method="partial_payment",
                affordability_status="affordable_with_plan",
                payments=[
                    (request.request_date, base_amount_safe_to_pay),
                    (base_earliest_full_date, remaining),
                ],
                spending_changes=[],
                completes_by_deadline=True,
            )
        )

    # --- installments -----------------------------------------------------
    if "installments" in accepted and profile.max_installment_months is not None:
        for opt in payment_options:
            if opt.payment_method != "installments":
                continue
            # Malformed/degenerate options are skipped rather than crashing
            # or producing a nonsensical schedule (item 9): a non-positive
            # payment count can't build a schedule at all, and a
            # non-positive frequency would make dates run backwards or not
            # advance.
            if opt.first_payment_date is None or not opt.payment_frequency_days:
                continue
            if opt.payment_frequency_days <= 0 or opt.number_of_payments <= 0:
                continue
            duration_months = _installment_duration_months(opt)
            if duration_months > Decimal(profile.max_installment_months):
                continue
            schedule: List[Tuple[date, Decimal]] = []
            d = opt.first_payment_date
            for i in range(opt.number_of_payments):
                schedule.append((d, opt.payment_amount))
                d = d + timedelta(days=opt.payment_frequency_days)

            spending_changes: List[SpendingChange] = []
            if not is_payment_schedule_safe(timeline, schedule):
                # The schedule itself is fixed by the supplied option and is
                # never altered; a spending change can only ever make that
                # same fixed schedule safe against the forecast (item 6).
                changes = find_minimal_spending_changes(
                    financials, fx, request, timeline, future_flows, schedule,
                )
                if changes is None:
                    continue
                spending_changes = changes

            last_date = schedule[-1][0]
            plans.append(
                Plan(
                    method="installments",
                    affordability_status="affordable_with_plan",
                    payments=schedule,
                    spending_changes=spending_changes,
                    payment_option_id=opt.payment_option_id,
                    completes_by_deadline=(last_date <= request.desired_completion_date),
                )
            )

    return plans


def choose_best_plan(plans: List[Plan]) -> Optional[Plan]:
    if not plans:
        return None
    return sorted(plans, key=_rank_key)[0]
