"""
facts.py
--------

The structured-fact schema shared by message and image extraction, plus the
deterministic logic that merges validated facts into the Phase 1 financial
model. No fact-extraction code (message_extraction.py, vision_extraction.py)
ever touches a balance, a projected cash flow, or a decision directly --
everything funnels through the pure functions in this module, which are
unit-testable independently of any LLM call.

Validated fact types:
    salary_change            confirmed change to ongoing salary (amount
                              and/or effective date)
    salary_end                employment/contract/gig ended -- stop
                              projecting that income
    household_salary_end      one job ended and the notice states the
                              household's remaining monthly salary
    salary_reduction          a temporary, approved reduction for the next
                              pay cycle only
    confirmed_future_income   a new confirmed credit not yet in the ledger
                              (new job's first salary, an approved invoice
                              payment, ...)
    unconfirmed_income        a bonus/commission/payout/prize that is not
                              yet approved or credited -- never spendable
    refund_status              a refund/foreign-currency charge whose final
                              amount is not yet settled
    transfer_wash              a debit/credit pair that is just money moving
                              between the user's own accounts
    investment_non_cash        a portfolio valuation change -- no cash moved
    event_amendment            amends a specific, already-known event (by
                              related_event_id) or a whole recurring series
                              (e.g. a lease renewal raising rent by X%)
    event_cancellation         explicitly cancels a specific event
    merchant_final_amount      a merchant/service confirms the final amount
                              for an event (usually paired with an image)
    other_relevant_financial_fact  informational; no ledger action

Conflict-resolution precedence (Phase 2C, exact order from
problem_statement.md):
    1. an explicit cancellation/settlement/amendment
    2. a newer record from the same source
    3. a settled event over an estimate/forecast
    4. the financially safer interpretation

Nothing here ever lets a message override a settled transaction without
sufficient evidence: only facts carrying either a `related_event_id` (a
direct, dataset-supplied 1:1 link) or an unambiguous `target_category` scoped
to one user (never a fuzzy amount-similarity match) are ever applied.

Salary lifecycle boundaries (Phase 5A)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
``salary_change`` originally only ever updated an *existing* projected
occurrence (found by category among already-projected flows). That silently
did nothing when a recently-interrupted income stream (a real gap in settled
history -- e.g. an unpaid-leave period) had not yet accumulated enough
occurrences under its post-interruption description to be detected as a
regular series at all (see events.py's `_detect_regular_series`): there was
no projected occurrence left to update. `salary_change` now falls back to
creating the confirmed occurrence (and, absent an existing series for that
category, projecting its own monthly continuation) exactly the way
`confirmed_future_income` already does below -- a message confirming a
stream resumes is functionally the same evidence whether or not the ledger
alone had already re-established the pattern. The structural counterpart --
detecting that an established series has *ended*, purely from the ledger,
with no message at all -- lives in events.py's `_lifecycle_cap_date`; the
two are independent fixes for the two directions of the same underlying gap
(a description change marking a real lifecycle boundary that exact-text
grouping cannot see on its own).

Interaction hardening (Phase 5A-hardening)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
B1 -- a terminated (lifecycle-capped) series must not block its own
message-confirmed resumption from continuing monthly. The "does an existing
series already cover this category going forward" check used by both
`salary_change`'s fallback and `confirmed_future_income` originally asked
only "does *any* series for this category exist" -- but a series that is
lifecycle-capped at or before the resumption date has, by construction,
already stopped projecting anything past that point (see events.py's
`project_recurring_cashflows`), so its mere existence must not be read as
"this category's future is already covered." `_dominant_active_series` below
identifies the user's single DOMINANT series for this category (mirroring
events.py's own dominance convention) and only counts it when it is not
capped by the date in question. This only ever makes the fix MORE willing to
create a continuation, never less -- a dominant series that genuinely is
still active (uncapped, or capped after the point in question) still
suppresses the redundant continuation exactly as before. Scoping to the
DOMINANT series specifically (rather than "any series in this category")
also prevents a message about the primary stream from being matched against,
and silently overwriting, an unrelated smaller coexisting income series --
see `_dominant_active_series`'s own docstring ("do not merge unrelated
salaries").
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Mapping, Optional

from events import CashFlow, UserFinancials, RecurringSeries, add_months

FACT_TYPES = {
    "salary_change", "salary_end", "salary_reduction", "confirmed_future_income",
    "household_salary_end",
    "unconfirmed_income", "refund_status", "transfer_wash", "investment_non_cash",
    "event_amendment", "event_cancellation", "merchant_final_amount",
    "other_relevant_financial_fact",
}

# Fact types that can, in principle, change the deterministic forecast.
# Everything else is informational/audit-trail only.
ACTIONABLE_FACT_TYPES = {
    "salary_change", "salary_end", "household_salary_end", "salary_reduction", "confirmed_future_income",
    "event_amendment", "event_cancellation",
}
SALARY_TERMINATIONS = {"salary_end", "household_salary_end"}
SALARY_AMENDMENTS = {"salary_change", "salary_reduction"}


@dataclass(frozen=True)
class MessageFact:
    message_id: str
    user_id: str
    request_id: Optional[str]
    related_event_id: Optional[str]
    fact_type: str
    amount: Optional[Decimal]
    currency: Optional[str]
    percentage_change: Optional[Decimal]
    effective_date: Optional[date]
    settlement_date: Optional[date]
    target_category: Optional[str]
    confirmed: bool
    source_type: str
    sent_at: str
    confidence: float
    note: str = ""
    recurs_monthly: Optional[bool] = None

    def __post_init__(self):
        if self.fact_type not in FACT_TYPES:
            raise ValueError(f"Unknown fact_type {self.fact_type!r}")


def evidence_time(value: str) -> Optional[datetime]:
    """Return UTC availability, using end of day for a date-only record."""
    if not value:
        return None
    value = value.strip()
    try:
        if len(value) == 10:
            return datetime.combine(date.fromisoformat(value), time.max, timezone.utc)
        timestamp = datetime.fromisoformat(value)
        return timestamp.astimezone(timezone.utc) if timestamp.tzinfo is not None else None
    except (ValueError, OverflowError):
        return None


def _sent_at_key(fact: MessageFact) -> datetime:
    return evidence_time(fact.sent_at) or datetime.min.replace(tzinfo=timezone.utc)


def resolve_conflicts(facts: List[MessageFact], *, payroll_anchors: Optional[Mapping[str, str]] = None) -> List[MessageFact]:
    """Apply the Phase 2C precedence order within each (user, scope) group,
    where "scope" is the related_event_id if present, else the
    target_category. Groups with no scope at all (nothing to conflict over)
    pass through unchanged. Facts that are not "confirmed" never win over a
    confirmed one in the same scope, regardless of recency."""
    by_scope: Dict[tuple, List[MessageFact]] = {}
    passthrough: List[MessageFact] = []
    for f in facts:
        scope = f.related_event_id or f.target_category
        if f.fact_type in (SALARY_AMENDMENTS | SALARY_TERMINATIONS) and payroll_anchors and scope:
            scope = payroll_anchors.get(scope, scope)
        # An end sets a boundary for its stream. Keep it alongside
        # amendments, which may still apply to paydays before that boundary.
        if not scope or f.fact_type not in ACTIONABLE_FACT_TYPES:
            passthrough.append(f)
            continue
        by_scope.setdefault((f.user_id, scope, f.fact_type in SALARY_TERMINATIONS), []).append(f)

    resolved: List[MessageFact] = list(passthrough)
    for _scope, group in by_scope.items():
        if len(group) == 1:
            resolved.append(group[0])
            continue
        # 1. explicit cancellation/amendment beats a same-scope non-amendment.
        cancellations = [f for f in group if f.fact_type == "event_cancellation"]
        if cancellations:
            resolved.extend(sorted(cancellations, key=_sent_at_key)[-1:])
            continue
        # confirmed facts always outrank unconfirmed ones in the same scope.
        confirmed = [f for f in group if f.confirmed]
        pool = confirmed or group
        # 2. newer record from the same source wins among what's left.
        by_source: Dict[str, List[MessageFact]] = {}
        for f in pool:
            by_source.setdefault(f.source_type, []).append(f)
        for _source, same_source in by_source.items():
            resolved.append(sorted(same_source, key=_sent_at_key)[-1])
    return resolved


def apply_image_amount(event_amount_overrides: Dict[str, Decimal], event_id: str, amount: Decimal) -> None:
    event_amount_overrides[event_id] = amount


def _belongs_to_series(flow: CashFlow, series: RecurringSeries) -> bool:
    return (flow.amount > 0 and flow.category == series.category and (
        series.last_occurrence_event_id in {flow.event_id, flow.reference_event_id}
        or (flow.description, flow.original_currency) == (series.description, series.currency)
    ))


def _linked_salary_series(regular_series: List[RecurringSeries], flow: Optional[CashFlow]) -> Optional[RecurringSeries]:
    if flow is None:
        return None
    matches = [s for s in regular_series if s.direction == "credit" and _belongs_to_series(flow, s)]
    return matches[0] if len(matches) == 1 else None


def _dominant_active_series(
    regular_series: List[RecurringSeries], category: str, from_date: date,
    linked: Optional[CashFlow] = None,
) -> Optional[RecurringSeries]:
    """The user's single DOMINANT (largest typical_amount) credit series for
    ``category`` -- mirroring events.py's own dominance convention
    (`build_user_financials`'s "dominant series" guard, the one series
    eligible for lifecycle capping in the first place) -- but only if that
    dominant series is still active as of ``from_date`` (its
    `lifecycle_cap_date` is None or after ``from_date``); returns None
    otherwise, including when the category has no series at all.

    Deliberately does NOT fall back to some smaller, merely-still-active
    series when the dominant one is capped: a user's primary salary ending
    means there is no unambiguous "the salary" left to update or continue,
    even if a smaller, unrelated side-income series happens to still be
    active in the same category. A category-only match (ignoring dominance)
    would otherwise silently rewrite that unrelated stream's own flows when
    a message about the terminated primary stream arrives -- see the module
    docstring's "Interaction hardening" section (B1, "do not merge unrelated
    salaries")."""
    candidates = [s for s in regular_series if s.category == category and s.direction == "credit"]
    if linked is not None:
        target = _linked_salary_series(candidates, linked)
        candidates = [target] if target else []
    if not candidates:
        return None
    dominant = max(candidates, key=lambda s: s.typical_amount)
    if dominant.lifecycle_cap_date is not None and dominant.lifecycle_cap_date <= from_date:
        return None
    return dominant


def apply_facts_to_flows(
    facts: List[MessageFact],
    future_flows: List[CashFlow],
    regular_series: List[RecurringSeries],
    request_date: date,
    window_end: date,
    home_currency: str,
    fx,
    *,
    known_ledger: Optional[Mapping[str, CashFlow]] = None,
) -> List[CashFlow]:
    """Post-process the already-projected cash flows and the ledger's future
    flows according to the resolved, actionable facts. Returns a new list;
    never mutates the inputs. Only facts with a resolvable scope
    (related_event_id, or a target_category matched against this user's own
    detected series) are ever applied."""
    flows = list(future_flows)
    ledger = known_ledger if known_ledger is not None else {
        flow.event_id: flow for flow in future_flows if flow.event_id and flow.source == "ledger"
    }
    payroll_anchors = {}
    for fact in facts:
        if fact.fact_type in (SALARY_AMENDMENTS | SALARY_TERMINATIONS) and fact.related_event_id:
            series = _linked_salary_series(regular_series, ledger.get(fact.related_event_id))
            if series is not None:
                payroll_anchors[fact.related_event_id] = series.last_occurrence_event_id
    facts = resolve_conflicts(facts, payroll_anchors=payroll_anchors)
    # Resolve changes before imposing terminations so a later ordinary
    # amendment cannot recreate income past the employment end.
    facts = sorted(facts, key=lambda fact: fact.fact_type in SALARY_TERMINATIONS)

    for f in facts:
        if not f.confirmed:
            continue
        linked = ledger.get(f.related_event_id) if f.related_event_id else None
        if f.fact_type in SALARY_AMENDMENTS and f.related_event_id and linked is None:
            continue
        if f.fact_type == "event_cancellation" and f.related_event_id:
            flows = [cf for cf in flows if cf.event_id != f.related_event_id]

        elif f.fact_type in SALARY_TERMINATIONS:
            category = f.target_category or "salary"
            effective = f.effective_date or request_date
            payroll = [s for s in regular_series if s.category == category and s.direction == "credit"]
            if f.related_event_id:
                terminated = _linked_salary_series(payroll, linked)
                flows = [cf for cf in flows if not (
                    cf.flow_date >= effective and cf.amount > 0 and cf.category == category
                    and (f.related_event_id in {cf.event_id, cf.reference_event_id}
                         or (terminated is not None and _belongs_to_series(cf, terminated)))
                )]
                continue

            survivors = []
            if f.fact_type == "household_salary_end":
                candidates = [s for s in payroll if s.cadence == "monthly_day_of_month"
                             and s.currency == f.currency
                             and (s.lifecycle_cap_date is None or s.lifecycle_cap_date > effective)]
                survivors = [s for s in candidates if s.typical_amount == f.amount]
                if not survivors and len(payroll) == 2:
                    # A changed amount can corroborate the only still-current
                    # cadence when the other established stream has lapsed.
                    survivors = [s for s in candidates if add_months(s.last_occurrence_date, 1) >= effective]
            survivor = survivors[0] if len(survivors) == 1 else None
            ended = [series for series in payroll if series is not survivor]
            flows = [cf for cf in flows if not (
                cf.category == category and cf.amount > 0 and cf.flow_date >= effective
                and (cf.source == "recurring_projection" or any(_belongs_to_series(cf, series) for series in ended))
                and (survivor is None or not _belongs_to_series(cf, survivor))
            )]
            if survivor is not None and f.amount != survivor.typical_amount:
                flows = [
                    replace(cf, amount=fx.convert(f.amount, survivor.currency, home_currency, cf.flow_date,
                                                 event_id=survivor.last_occurrence_event_id), original_amount=f.amount)
                    if cf.source == "recurring_projection" and cf.flow_date >= effective
                    and cf.reference_event_id == survivor.last_occurrence_event_id
                    and cf.original_amount == survivor.typical_amount else cf
                    for cf in flows
                ]

        elif f.fact_type == "salary_reduction" and f.amount is not None:
            category = f.target_category or "salary"
            series = _dominant_active_series(regular_series, category, request_date, linked)
            replaced_first = False
            new_flows = []
            for cf in sorted(flows, key=lambda c: c.flow_date):
                if (not replaced_first and cf.category == category
                        and cf.source == "recurring_projection" and cf.amount > 0
                        and series is not None and _belongs_to_series(cf, series)):
                    reduced_home = fx.convert(f.amount, f.currency or home_currency, home_currency, cf.flow_date)
                    if reduced_home >= cf.amount:
                        new_flows.append(cf)
                        continue
                    # A "reduction" fact must actually reduce the amount.
                    # If the detected series (built from settled history) is
                    # already at or below the stated figure -- e.g. a later
                    # settled payslip already reflects a deeper cut than
                    # this message describes -- the settled ledger wins per
                    # Phase 2C precedence ("settled event over an estimate")
                    # and this fact is a no-op rather than an accidental
                    # increase.
                    new_flows.append(CashFlow(
                        flow_date=cf.flow_date, amount=reduced_home, category=cf.category,
                        description=cf.description + " (reduced per message)", event_id=None,
                        source="recurring_projection", flexibility=cf.flexibility,
                        minimum_allowed_amount=cf.minimum_allowed_amount,
                        original_amount=f.amount, original_currency=f.currency or home_currency,
                        reference_event_id=cf.reference_event_id,
                    ))
                    replaced_first = True
                else:
                    new_flows.append(cf)
            flows = new_flows

        elif (f.fact_type == "salary_change" and f.amount is None and f.effective_date is not None):
            # Date-only amendment ("your confirmed salary is now expected on
            # DATE, replacing the date shown earlier"): this corrects the
            # *date* of the very next occurrence, not the amount, and not
            # every future occurrence -- only the single upcoming payment
            # this message is about.
            category = f.target_category or "salary"
            series = _dominant_active_series(regular_series, category, request_date, linked)
            upcoming = sorted(
                [cf for cf in flows if cf.category == category and cf.source == "recurring_projection"
                 and cf.amount > 0 and cf.flow_date > request_date and series is not None
                 and _belongs_to_series(cf, series)],
                key=lambda c: c.flow_date,
            )
            if upcoming and upcoming[0].flow_date != f.effective_date and request_date < f.effective_date <= window_end:
                target = upcoming[0]
                flows = [cf for cf in flows if cf is not target]
                flows.append(CashFlow(
                    flow_date=f.effective_date,
                    amount=fx.convert(target.original_amount, target.original_currency, home_currency, f.effective_date),
                    category=target.category,
                    description=target.description + " (date corrected per message)", event_id=None,
                    source="recurring_projection", flexibility=target.flexibility,
                    minimum_allowed_amount=target.minimum_allowed_amount,
                    original_amount=target.original_amount, original_currency=target.original_currency,
                    reference_event_id=target.reference_event_id,
                ))

        elif f.fact_type == "salary_change" and f.amount is not None:
            category = f.target_category or "salary"
            effective = f.effective_date or request_date
            # Scope the update to the single DOMINANT active series' own
            # description, not the whole category: a category-only match
            # would silently rewrite an unrelated, coexisting smaller income
            # stream's flows too (see `_dominant_active_series` and the
            # module docstring's "do not merge unrelated salaries"). When no
            # active series exists at all (e.g. the terminated case this
            # message is resuming), there is nothing of this user's own to
            # match against, so the loop below updates nothing and falls
            # through to the creation path.
            target_series = _dominant_active_series(regular_series, category, effective, linked)
            anchor = payroll_anchors.get(f.related_event_id, f.related_event_id)
            single_payday = f.recurs_monthly is False and f.effective_date is not None
            if single_payday and not request_date < effective <= window_end:
                continue
            already_booked = (
                linked is not None and linked.amount > 0 and linked.category == category
                and linked.flow_date == effective and request_date < effective <= window_end
            )
            single_target = None
            if single_payday and target_series is not None:
                # A dated confirmation can move one occurrence within its
                # pay month. Preserve the rest of the established stream.
                eligible = [
                    cf for cf in flows if cf.source == "recurring_projection"
                    and cf.reference_event_id == target_series.last_occurrence_event_id
                    and (cf.flow_date.year, cf.flow_date.month) == (effective.year, effective.month)
                ]
                single_target = min(eligible, key=lambda cf: abs(cf.flow_date - effective), default=None)
            new_flows = []
            updated_any = False
            for cf in flows:
                same_series = (cf.category == category and cf.source == "recurring_projection"
                               and target_series is not None
                               and cf.reference_event_id == target_series.last_occurrence_event_id)
                booked_occurrence = already_booked and cf.event_id == linked.event_id
                updates_occurrence = cf is single_target if single_payday else same_series and cf.flow_date >= effective
                if booked_occurrence or updates_occurrence:
                    payment_date = effective if single_payday else cf.flow_date
                    new_amount = fx.convert(f.amount, f.currency or home_currency, home_currency, payment_date)
                    new_flows.append(replace(
                        cf, flow_date=payment_date, amount=new_amount,
                        original_amount=f.amount,
                        original_currency=f.currency or home_currency,
                    ))
                    updated_any = True
                else:
                    new_flows.append(cf)
            flows = new_flows
            if not updated_any and not already_booked and request_date < effective <= window_end:
                # No existing projected occurrence of this category to
                # update -- e.g. a recently-interrupted income stream (a
                # real gap in settled history, not yet 3 occurrences under
                # its new description -- see events.py's "Salary lifecycle
                # boundaries") that this message now confirms is resuming.
                # Mirrors confirmed_future_income's own-anchor continuation
                # immediately below: create the confirmed occurrence, and,
                # if no regular series already covers this category,
                # continue it monthly like every other "first payment of a
                # confirmed stream" case in this dataset.
                home_amount = fx.convert(f.amount, f.currency or home_currency, home_currency, effective)
                flows.append(CashFlow(
                    flow_date=effective, amount=home_amount, category=category,
                    description=f"Confirmed salary per message ({f.message_id})",
                    event_id=None, source="recurring_projection", flexibility="fixed",
                    minimum_allowed_amount=None, original_amount=f.amount,
                    original_currency=f.currency or home_currency, reference_event_id=anchor,
                ))
                # Older typed salary-change callers express an ongoing series
                # update. CSV extraction explicitly distinguishes a single payment.
                if f.recurs_monthly is not False and _dominant_active_series(regular_series, category, effective) is None:
                    next_date = add_months(effective, 1)
                    while next_date <= window_end:
                        flows.append(CashFlow(
                            flow_date=next_date, amount=fx.convert(f.amount, f.currency or home_currency,
                                                                 home_currency, next_date), category=category,
                            description=f"Salary resuming, projected continuation (message {f.message_id})",
                            event_id=None, source="recurring_projection", flexibility="fixed",
                            minimum_allowed_amount=None, original_amount=f.amount,
                            original_currency=f.currency or home_currency, reference_event_id=anchor,
                        ))
                        next_date = add_months(next_date, 1)

        elif f.fact_type == "confirmed_future_income" and f.amount is not None:
            settle = f.settlement_date or f.effective_date
            if settle is not None and request_date < settle <= window_end:
                home_amount = fx.convert(f.amount, f.currency or home_currency, home_currency, settle)
                series = _linked_salary_series(regular_series, linked) if f.recurs_monthly else None
                anchor = series.last_occurrence_event_id if series else f.related_event_id
                if linked is None or linked.amount <= 0:
                    flows.append(CashFlow(
                        flow_date=settle, amount=home_amount,
                        category=f.target_category or "salary",
                        description=f"Confirmed future income (message {f.message_id})",
                        event_id=None, source="recurring_projection" if f.recurs_monthly else "confirmed_income",
                        flexibility="fixed", minimum_allowed_amount=None, original_amount=f.amount,
                        original_currency=f.currency or home_currency,
                        reference_event_id=anchor if f.recurs_monthly else None,
                    ))
                # Confirmation of one payment is not evidence of a cadence.
                if f.recurs_monthly and _dominant_active_series(
                    regular_series, f.target_category or "salary", settle
                ) is None:
                    next_date = add_months(settle, 1)
                    while next_date <= window_end:
                        flows.append(CashFlow(
                            flow_date=next_date, amount=fx.convert(f.amount, f.currency or home_currency,
                                                                 home_currency, next_date),
                            category=f.target_category or "salary",
                            description=f"Confirmed future income, projected continuation (message {f.message_id})",
                            event_id=None, source="recurring_projection", flexibility="fixed",
                            minimum_allowed_amount=None, original_amount=f.amount,
                            original_currency=f.currency or home_currency, reference_event_id=anchor,
                        ))
                        next_date = add_months(next_date, 1)

        elif f.fact_type == "event_amendment" and f.percentage_change is not None and f.target_category:
            effective = f.effective_date or request_date
            factor = (Decimal(1) + f.percentage_change / Decimal(100))
            new_flows = []
            for cf in flows:
                if cf.category == f.target_category and cf.flow_date >= effective and cf.amount < 0:
                    new_flows.append(CashFlow(
                        flow_date=cf.flow_date, amount=cf.amount * factor, category=cf.category,
                        description=cf.description + " (amended per message)", event_id=cf.event_id,
                        source=cf.source, flexibility=cf.flexibility,
                        minimum_allowed_amount=cf.minimum_allowed_amount,
                        original_amount=cf.original_amount, original_currency=cf.original_currency,
                        reference_event_id=cf.reference_event_id,
                    ))
                else:
                    new_flows.append(cf)
            flows = new_flows

        # unconfirmed_income, refund_status, transfer_wash (no
        # related_event_id), investment_non_cash, merchant_final_amount,
        # other_relevant_financial_fact: intentionally no ledger action.

    return flows
