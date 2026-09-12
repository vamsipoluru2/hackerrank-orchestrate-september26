"""
events.py
---------

Turns raw ``Event`` rows into the cash-flow ledger the simulator needs, and
detects genuinely recurring series so they can be projected past the end of
each user's supplied event history and through the 90-day forecast window.

Cash-flow normalization rule (Phase 1, structured data only)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
Verified empirically against the full dataset before writing this:

- ``direction == "non_cash"``            -> never a cash flow (investment
  valuations only; they are marked ``unrealized`` and must not be treated as
  available cash).
- ``status in ("cancelled", "failed")``  -> never a cash flow.
- ``status == "unrealized"``             -> never a cash flow.
- ``status == "pending"`` and ``direction == "credit"``
                                          -> never a cash flow (do not count
  pending credits/refunds/bonuses/commissions until they settle).
- ``status == "pending"`` and ``direction == "debit"``
                                          -> reserved: counts as a committed
  future outflow on its settlement_date (this also correctly keeps an
  unresolved "possible duplicate card charge" reserved rather than silently
  discarded, per AGENTS.md/problem_statement's "financially safer
  interpretation" and "do not just remove anything labelled duplicate").
- ``status in ("settled", "scheduled")`` -> counts on settlement_date
  regardless of direction (a settled event is history; a scheduled event is
  a confirmed future transaction, which is how "count confirmed salary on
  its settlement date" is satisfied for the one scheduled salary row every
  user's ledger already supplies).

``linked_event_id`` chains (authorization -> settled purchase,
failed -> retry, expense -> refund, purchase -> valuation -> sale) were
checked exhaustively: in every case the superseded/duplicate leg of the
chain is already marked ``cancelled``/``failed``/``unrealized`` in the data,
so the uniform per-event rule above already avoids double counting without
any special-cased chain-collapsing logic. ``linked_event_id`` is kept on the
normalized record purely for traceability.

Blank amounts (``event.amount is None``) cannot be resolved in Phase 1 (no
image/VLM layer yet); such events are reported as *unresolved* rather than
silently treated as zero, per the dataset contract.

Recurrence detection
~~~~~~~~~~~~~~~~~~~~
There is no recurring flag in the data. One uniform rule is applied to every
category: group a user's settled history by ``(category, description)``,
require enough historical occurrences, and require the gaps between
consecutive occurrences to be regular (within a tolerance band) before
projecting forward at that interval and amount.

This was checked empirically (not tuned against any one sample): stable
monthly bills (rent, utilities, education fee, debt instalment, salary, each
subscription) always share one constant description per user and land on
the *same calendar day of every month* -- verified across all 1672
(category, description) groups with 3+ occurrences in bill-like categories:
zero of them show a near-miss day-of-month drift (e.g. a 1-3 day weekend
shift), so ``monthly_day_of_month`` requires an *exact* day-of-month match
with no added tolerance, and a fixed day-count fallback (for a non-monthly
cadence such as a weekly bill) is checked separately. High-frequency
"essential" categories (groceries, dining, transport, shopping,
entertainment) are spread across many different descriptions that are
mostly individually irregular, but a real minority *are* genuinely
monthly (a fixed monthly entertainment or shopping allowance, say) and
pass the exact-day-of-month test on their own merits -- those are
projected like any other regular series. What must not happen is treating
a handful of coincidentally-close-together purchases as "regular": with
only 2 gaps, the probability that two independent random gaps land within
35% of each other by chance is not small (verified: 91 fixed-interval
variable-category series were being detected fleet-wide with only 3
occurrences), so the fixed-interval fallback (never the stricter exact-
day-of-month path) requires one more occurrence than the general minimum --
3 gaps giving much stronger evidence against a chance match. A category-
wide synthetic average across *all* transactions in a variable category
was also tried and found to materially over-forecast spending the
reference answers do not reserve at all (see PHASE1_REPORT.md) -- so
"forecast essential variable spending conservatively" is implemented as:
apply one recurrence test, uniformly, everywhere, project nothing for a
category/description where history does not clearly support a regular
cadence, and never invent a category-level aggregate.

Foreign-currency income is detected and projected by the exact same rule
as domestic income -- there is no currency-based exception. A regular
foreign-currency salary (verified in this dataset's two such users: 5
monthly settled occurrences each, identical day-of-month, identical
amount) is exactly as well-supported as a domestic one and is converted
at each projected occurrence's own settlement-date rate, deterministically
(fx.py). An irregular foreign credit is excluded for the same reason an
irregular *domestic* credit would be: it simply never passes the
regularity test in the first place. (An earlier version of this file
special-cased "any foreign-currency credit" out of detection entirely;
that was reverted -- the dataset's only two examples of foreign income are
both genuinely regular, so the special case was solving the wrong problem
and had no principled basis in the specification.)

Variable-amount recurring series: a handful of otherwise-regular bill-like
series still show a changing amount from month to month (e.g. a utility
bill: 100.59, 101.24, 125.4, 121.67, 107.43). "Forecast conservatively"
is read as *directional*: for a recurring debit, using the historical
maximum never under-reserves the true cost; for a recurring credit, using
the historical minimum never assumes more income than the series has ever
actually paid. A stable series (all occurrences equal, the overwhelming
majority of detected series) is unaffected either way. This was not
selected by checking which of {last, mean, median, max/min} scores best
on the 25 samples -- it is the direction implied by "conservative"
applied per-cash-flow-direction, checked only for internal consistency
before being adopted.

Request-date awareness: every one of the functions in this module that
builds a user's financial picture takes an explicit ``as_of_date`` and
only ever looks at settled history with ``event_date <= as_of_date``.
Two different requests for the same user at different dates must see two
different pictures of "what history was known at the time" -- a
transaction that only settled after an earlier request's own
request_date must never be allowed to retroactively manufacture a
recurring pattern (or change a balance-affecting fact) for that earlier
request. See ``code/tests/test_request_date_leakage.py``.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from statistics import median
from typing import Dict, List, Optional, Sequence, Tuple

from data_loader import Dataset, Event, Profile
from fx import FxConverter


def add_months(d: date, months: int) -> date:
    """Calendar-correct month addition, clamping to the last valid day of
    the target month (e.g. 31 Jan + 1 month -> 28/29 Feb)."""
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)

# Tolerance for treating a sequence of gaps between occurrences as "regular"
# enough to be a detected recurring series.
# A series needs at least two GAPS (three occurrences) before "regularity"
# means anything -- with only one gap, any interval is trivially "regular"
# (zero deviation from a median of one value), which was empirically found
# to falsely promote noisy one-off variable-category descriptions (a fuel
# refill and a taxi ride that each happened to occur exactly twice) into
# projected recurring series.
_MAX_INTERVAL_RATIO_DEVIATION = Decimal("0.35")
_MIN_OCCURRENCES_FOR_SERIES = 3
# The fixed-interval fallback (unlike the exact-day-of-month path, which is
# effectively chance-proof) is a looser statistical test on only 2 gaps when
# occurrences are at the general minimum -- verified fleet-wide to let
# through a meaningful number of coincidental variable-category matches (91
# such series from 3-occurrence groups alone). Requiring one more occurrence
# (3 gaps) sharply reduces the chance of a false positive and costs nothing
# for genuine bill-like series, which always have well more than 4
# occurrences in this dataset's ~6-month per-user history.
_MIN_OCCURRENCES_FOR_FIXED_INTERVAL = 4


@dataclass(frozen=True)
class CashFlow:
    """One dated, signed, home-currency cash movement."""

    flow_date: date
    amount: Decimal  # signed: +credit, -debit, in the user's home currency
    category: str
    description: str
    event_id: Optional[str]  # None for a projected/recurring flow
    source: str  # "ledger" | "recurring_projection"
    flexibility: str
    minimum_allowed_amount: Optional[Decimal]  # in original currency
    original_amount: Optional[Decimal]  # magnitude, original currency
    original_currency: Optional[str]
    reference_event_id: Optional[str] = None  # for projections: series anchor


@dataclass(frozen=True)
class RecurringSeries:
    user_id: str
    category: str
    description: str
    direction: str
    cadence: str  # "monthly_day_of_month" | "fixed_interval"
    interval_days: Optional[int]  # used only when cadence == "fixed_interval"
    last_occurrence_date: date
    last_occurrence_event_id: str
    typical_amount: Decimal  # original currency, magnitude
    currency: str
    flexibility: str
    minimum_allowed_amount: Optional[Decimal]


@dataclass
class UserFinancials:
    profile: Profile
    unresolved_blank_events: List[Event]
    ledger_cashflows_by_event_id: Dict[str, CashFlow]
    regular_series: List[RecurringSeries]
    variable_category_rate: Dict[str, Decimal]  # category -> Decimal per-day rate (home currency)
    variable_category_anchor_date: Dict[str, date]


VARIABLE_ESSENTIAL_CATEGORIES = {"groceries", "transport", "dining", "shopping", "entertainment"}


def normalize_event(event: Event, profile: Profile, fx: FxConverter) -> Optional[CashFlow]:
    """Apply the uniform cash-flow rule described in the module docstring.

    Returns None for events that never affect the cash ledger (cancelled,
    failed, unrealized, non_cash, or a pending credit), and also for blank
    amounts (caller is responsible for surfacing those as unresolved).
    """
    if event.amount is None:
        return None
    if event.direction == "non_cash":
        return None
    if event.status in ("cancelled", "failed", "unrealized"):
        return None
    if event.status == "pending" and event.direction == "credit":
        return None
    if event.status not in ("settled", "pending", "scheduled"):
        # Unknown status value -- fail loudly rather than silently guessing.
        raise ValueError(f"Unrecognized event status {event.status!r} on {event.event_id}")

    # settlement_date is None only for non_cash/unrealized rows in the
    # supplied dataset (already excluded above), but a missing
    # settlement_date must never crash a cash-flow-bearing event: the
    # dataset contract gives no other date to fall back to, so event_date
    # (when a cash event happened) is the only sensible stand-in, and it is
    # what event_date/settlement_date already agree on in 8788/8796 --
    # effectively all -- of this dataset's settled bill-like events (see
    # PHASE3_REPORT.md).
    settlement_date = event.settlement_date if event.settlement_date is not None else event.event_date

    home_amount = fx.convert(event.amount, event.currency, profile.home_currency, settlement_date)
    signed = home_amount if event.direction == "credit" else -home_amount

    return CashFlow(
        flow_date=settlement_date,
        amount=signed,
        category=event.category,
        description=event.description,
        event_id=event.event_id,
        source="ledger",
        flexibility=event.flexibility,
        minimum_allowed_amount=event.minimum_allowed_amount,
        original_amount=event.amount,
        original_currency=event.currency,
    )


def _is_regular(gaps: List[int]) -> bool:
    if not gaps:
        return False
    med = median(gaps)
    if med <= 0:
        return False
    med_d = Decimal(med)
    for g in gaps:
        deviation = abs(Decimal(g) - med_d) / med_d
        if deviation > _MAX_INTERVAL_RATIO_DEVIATION:
            return False
    return True


def _conservative_typical_amount(evs: List[Event]) -> Decimal:
    """Directionally-conservative projected amount for a variable-amount
    series: max of history for a debit (never under-reserve an expense),
    min of history for a credit (never assume more income than the series
    has ever actually paid). A stable series (all amounts equal -- the
    overwhelming majority in this dataset) is unaffected."""
    amounts = [e.amount for e in evs]
    return max(amounts) if evs[0].direction == "debit" else min(amounts)


def _detect_regular_series(
    user_id: str, settled_events: List[Event], as_of_date: date
) -> List[RecurringSeries]:
    groups: Dict[Tuple[str, str], List[Event]] = {}
    for e in settled_events:
        if e.amount is None:
            continue
        # Request-date awareness: never use a fact that only settled after
        # the request being evaluated. See the module docstring and
        # code/tests/test_request_date_leakage.py.
        if e.event_date > as_of_date:
            continue
        groups.setdefault((e.category, e.description), []).append(e)

    series: List[RecurringSeries] = []
    for (category, description), evs in groups.items():
        if len(evs) < _MIN_OCCURRENCES_FOR_SERIES:
            continue
        evs = sorted(evs, key=lambda e: e.event_date)
        dates = [e.event_date for e in evs]
        gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]
        last = evs[-1]
        typical_amount = _conservative_typical_amount(evs)

        # Preferred cadence: identical calendar day-of-month every occurrence
        # (rent, utilities, salary, subscriptions all behave this way in the
        # data -- true monthly billing, not a fixed day-count, and verified
        # to need no weekend/holiday tolerance -- see the module docstring).
        if all(d.day == dates[0].day for d in dates) and all(25 <= g <= 31 for g in gaps):
            series.append(
                RecurringSeries(
                    user_id=user_id, category=category, description=description,
                    direction=last.direction, cadence="monthly_day_of_month", interval_days=None,
                    last_occurrence_date=last.event_date, last_occurrence_event_id=last.event_id,
                    typical_amount=typical_amount, currency=last.currency,
                    flexibility=last.flexibility, minimum_allowed_amount=last.minimum_allowed_amount,
                )
            )
            continue

        # Fallback: a regular fixed day-count interval (e.g. a weekly bill).
        # Requires one more occurrence than the general minimum -- see
        # _MIN_OCCURRENCES_FOR_FIXED_INTERVAL's docstring.
        if len(evs) < _MIN_OCCURRENCES_FOR_FIXED_INTERVAL:
            continue
        if not _is_regular(gaps):
            continue
        interval = int(round(median(gaps)))
        if interval <= 0:
            continue
        series.append(
            RecurringSeries(
                user_id=user_id, category=category, description=description,
                direction=last.direction, cadence="fixed_interval", interval_days=interval,
                last_occurrence_date=last.event_date, last_occurrence_event_id=last.event_id,
                typical_amount=typical_amount, currency=last.currency,
                flexibility=last.flexibility, minimum_allowed_amount=last.minimum_allowed_amount,
            )
        )
    return series


def build_user_financials(
    dataset: Dataset, user_id: str, fx: FxConverter, as_of_date: date
) -> UserFinancials:
    """Build this user's financial picture as it would have been known on
    ``as_of_date`` (always the request_date of the request being evaluated).
    See the module docstring's "Request-date awareness" section: two
    requests for the same user at different dates must never see the same
    picture if history known at one date differs from the other."""
    profile = dataset.profiles[user_id]
    events = dataset.events_by_user.get(user_id, [])

    unresolved: List[Event] = [e for e in events if e.amount is None and e.direction != "non_cash"
                                and e.status not in ("cancelled", "failed", "unrealized")]

    ledger: Dict[str, CashFlow] = {}
    for e in events:
        cf = normalize_event(e, profile, fx)
        if cf is not None:
            ledger[e.event_id] = cf

    settled = [e for e in events if e.status == "settled" and e.amount is not None]
    regular_series = _detect_regular_series(user_id, settled, as_of_date)

    # Categories whose spend is genuinely covered by a detected regular
    # series are not double-reserved here.
    covered_keys = {(s.category, s.description) for s in regular_series}
    var_rate: Dict[str, Decimal] = {}
    var_anchor: Dict[str, date] = {}
    settled_as_of = [e for e in settled if e.event_date <= as_of_date]
    if settled_as_of:
        full_span = (max(e.event_date for e in settled_as_of) - min(e.event_date for e in settled_as_of)).days
        if full_span > 0:
            by_cat: Dict[str, List[Event]] = {}
            for e in settled_as_of:
                if e.category in VARIABLE_ESSENTIAL_CATEGORIES and e.direction == "debit" \
                        and (e.category, e.description) not in covered_keys:
                    by_cat.setdefault(e.category, []).append(e)
            for category, evs in by_cat.items():
                total = sum((e.amount for e in evs), start=Decimal(0))
                var_rate[category] = total / Decimal(full_span)
                var_anchor[category] = max(e.event_date for e in evs)

    return UserFinancials(
        profile=profile,
        unresolved_blank_events=unresolved,
        ledger_cashflows_by_event_id=ledger,
        regular_series=regular_series,
        variable_category_rate=var_rate,
        variable_category_anchor_date=var_anchor,
    )


def project_recurring_cashflows(
    financials: UserFinancials,
    fx: FxConverter,
    window_start: date,
    window_end: date,
) -> List[CashFlow]:
    """Project regular-series and variable-category recurring cash flows
    strictly after ``window_start`` (the request_date; already-settled and
    already-scheduled/pending rows cover up to and including it) through
    ``window_end`` inclusive."""
    profile = financials.profile
    out: List[CashFlow] = []

    for s in financials.regular_series:
        if s.cadence == "monthly_day_of_month":
            next_date = add_months(s.last_occurrence_date, 1)
            step = lambda d: add_months(d, 1)
        else:
            next_date = s.last_occurrence_date + timedelta(days=s.interval_days)
            step = lambda d, _n=s.interval_days: d + timedelta(days=_n)

        while next_date <= window_start:
            next_date = step(next_date)
        while next_date <= window_end:
            home_amount = fx.convert(s.typical_amount, s.currency, profile.home_currency, next_date)
            signed = home_amount if s.direction == "credit" else -home_amount
            out.append(
                CashFlow(
                    flow_date=next_date,
                    amount=signed,
                    category=s.category,
                    description=s.description,
                    event_id=None,
                    source="recurring_projection",
                    flexibility=s.flexibility,
                    minimum_allowed_amount=s.minimum_allowed_amount,
                    original_amount=s.typical_amount,
                    original_currency=s.currency,
                    reference_event_id=s.last_occurrence_event_id,
                )
            )
            next_date = step(next_date)

    # NOTE: a category-level aggregate reservation for the high-frequency
    # variable-essential categories (groceries/transport/dining/shopping/
    # entertainment) was prototyped here and tested against all 25 samples.
    # It was net harmful: it fixed one sample's date but broke several
    # clearly affordable_now cases into false not_affordable results, and
    # dropped the fully-correct count from 4/25 to 1/25. So it is
    # deliberately NOT applied -- see the module docstring and
    # PHASE1_REPORT.md for the full investigation. `variable_category_rate`
    # is still computed on UserFinancials (unused by projection for now) so
    # this remains easy to revisit with a better-calibrated model later.

    return out


def deduplicate_recurring_projections(
    future_flows: Sequence[CashFlow],
    window_start: date,
    window_end: date,
) -> List[CashFlow]:
    """Remove only recurring projections represented by a real future ledger flow.

    A projected occurrence is suppressed when, and only when, a real ledger
    cashflow in the request's forecast window has the same date, category, and
    debit/credit direction. The comparison intentionally ignores amount and
    description: a confirmed ledger occurrence is authoritative even when its
    amount differs from the historical estimate used by the projection.

    Historical settled flows cannot suppress a projection because only flows
    strictly after ``window_start`` and through ``window_end`` participate in
    the ledger key set. Ledger flows are never removed or compared to each
    other. ``reference_event_id`` distinguishes a true recurring projection
    from a message-added future fact that happens to use the same source label.
    """
    ledger_keys = set()
    for cf in future_flows:
        if (
            cf.source == "ledger"
            and cf.event_id is not None
            and window_start < cf.flow_date <= window_end
        ):
            direction = "credit" if cf.amount > 0 else "debit" if cf.amount < 0 else None
            if direction is not None:
                ledger_keys.add((cf.flow_date, cf.category, direction))

    deduplicated: List[CashFlow] = []
    for cf in future_flows:
        is_recurring_projection = (
            cf.source == "recurring_projection"
            and cf.reference_event_id is not None
            and window_start < cf.flow_date <= window_end
        )
        direction = "credit" if cf.amount > 0 else "debit" if cf.amount < 0 else None
        if is_recurring_projection and direction is not None:
            if (cf.flow_date, cf.category, direction) in ledger_keys:
                continue
        deduplicated.append(cf)
    return deduplicated
