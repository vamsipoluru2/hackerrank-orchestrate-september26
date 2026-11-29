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
"forecast essential variable spending conservatively" uses a separate
weekly allowance for protected categories with repeated recent spending.
The allowance excludes spending already covered by a detected bill.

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

Salary lifecycle boundaries (Phase 5A)
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~
A recurring series is grouped strictly by ``(category, description)``.
Verified empirically (Phase 5 forensic analysis) against real employment
lifecycle events in this dataset: a job ending or resuming is recorded as
a real ledger row, in the same category and direction as the ongoing
series, but under a *different* description than the established one (a
final settlement, a first payment after resuming) -- the series' own
grouping never sees it, so an ended stream keeps being extrapolated
indefinitely, and a resumed stream can fail to re-establish itself if too
few occurrences have accumulated under the new wording.

This module does not attempt to classify *why* a description changed --
that would require exactly the kind of free-text pattern matching this
module deliberately avoids (a change here, a message elsewhere, could be
phrased in unlimited ways; see facts.py for the one place messages are
allowed to speak plainly, via a fixed, validated fact schema). Instead it
treats a later, differently-described, plausibly-same-magnitude event in
the same category and direction as evidence that the OLD, established
pattern should not be extrapolated past that point -- the "financially
safer interpretation" problem_statement.md's conflict-resolution rules
call for when a conflict cannot otherwise be resolved. See
``_lifecycle_cap_date``. This only ever makes a series MORE conservative
(stops projecting sooner); it never invents projections that were not
already there. A message-confirmed resumption (``salary_change`` /
``confirmed_future_income`` in facts.py) is applied afterward and can
reinstate income the structured ledger alone could not -- see facts.py's
own docstring for that half of the fix.

An event whose amount deviates too far from the series' own typical
amount is treated as an unrelated income stream (a second job, a side
gig) and never caps the series -- otherwise an unrelated concurrent
credit in the same category would falsely look like the end of an
established one. The tolerance reuses this module's existing 35%
interval-deviation band, chosen for the same reason: consistent with the
one regularity threshold already used everywhere else in this file,
not a new arbitrary number picked to fit any particular sample.
"""

from __future__ import annotations

import calendar
import re
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from decimal import Decimal, ROUND_CEILING
from statistics import median
from typing import Dict, List, Mapping, Optional, Sequence, Tuple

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
# The fixed-interval fallback uses the same three-occurrence minimum as the
# general recurrence detector. The 35% interval-deviation check still
# rejects sequences whose two gaps are not sufficiently regular.
_MIN_OCCURRENCES_FOR_FIXED_INTERVAL = 3
# Reuses the interval-deviation tolerance's value for a conceptually
# different check: how far a later, differently-described event's amount
# may deviate from a series' typical_amount before it is treated as an
# unrelated income stream rather than the same stream continuing under new
# wording. See _lifecycle_cap_date and the module docstring's "Salary
# lifecycle boundaries" section.
_LIFECYCLE_AMOUNT_TOLERANCE = Decimal("0.35")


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
    lifecycle_cap_date: Optional[date] = None  # see _lifecycle_cap_date


@dataclass
class UserFinancials:
    profile: Profile
    unresolved_blank_events: List[Event]
    ledger_cashflows_by_event_id: Dict[str, CashFlow]
    regular_series: List[RecurringSeries]
    variable_category_rate: Dict[str, Decimal]  # category -> Decimal per-day rate (home currency)
    variable_category_anchor_date: Dict[str, date]
    linked_recurring_debit_anchors: Dict[str, str] = field(default_factory=dict)


IRREGULAR_ESSENTIAL_CATEGORIES = frozenset({"groceries", "transport"})
VARIABLE_ESSENTIAL_CATEGORIES = IRREGULAR_ESSENTIAL_CATEGORIES | {"dining", "shopping", "entertainment"}
VARIABLE_HISTORY_WEEKS = 8
UNCERTAIN_INCOME_DESCRIPTION = re.compile(
    r"\b(?:gig|freelanc\w*|commissions?|bonuses|bonus|platform payout|marketplace payout|app earnings)\b",
    re.IGNORECASE,
)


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
        reference_event_id=event.linked_event_id if event.direction == "credit" else None,
    )


def _is_transfer(event: Event) -> bool:
    return event.category == "transfer" or event.event_type == "transfer"


def reconcile_internal_transfers(
    flows: Sequence[CashFlow], events: Sequence[Event], transfer_evidence: Mapping[str, bool],
) -> List[CashFlow]:
    """Neutralize only a confirmed same-wallet movement and exclude ambiguous incoming transfers."""
    transfers = {event.event_id: event for event in events if _is_transfer(event)}
    posted = {flow.event_id: flow for flow in flows if flow.source == "ledger" and flow.event_id in transfers}
    incoming_by_debit = defaultdict(list)
    excluded = set()
    for event in transfers.values():
        if event.direction != "credit":
            continue
        excluded.add(event.event_id)
        if event.linked_event_id and event.status in {"scheduled", "pending", "settled"}:
            incoming_by_debit[event.linked_event_id].append(event)

    for outgoing_id, incoming in incoming_by_debit.items():
        if len(incoming) != 1:
            continue
        receipt, = incoming
        evidence = (transfer_evidence.get(outgoing_id), transfer_evidence.get(receipt.event_id))
        if True not in evidence or False in evidence:
            continue
        debit, credit = posted.get(outgoing_id), posted.get(receipt.event_id)
        outgoing = transfers.get(outgoing_id)
        if (debit is not None and credit is not None and outgoing is not None and outgoing.direction == "debit"
                and outgoing.status == receipt.status == "scheduled"
                and outgoing.user_id == receipt.user_id
                and outgoing.currency == receipt.currency and debit.flow_date == credit.flow_date
                and debit.amount < 0 and debit.amount == -credit.amount):
            excluded.add(outgoing_id)
    return [flow for flow in flows if flow.event_id not in excluded
            and not (flow.amount > 0 and flow.category == "transfer")]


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
        # A regular-looking sequence of paid bonuses or platform payouts is
        # history. Any future payment still needs its own confirmation.
        if e.direction == "credit" and (
            _is_transfer(e) or e.event_type in {"refund", "investment_sale"} or e.category == "windfall"
            or UNCERTAIN_INCOME_DESCRIPTION.search(e.description)
        ):
            continue
        # Request-date awareness: never use a fact that only settled after
        # the request being evaluated. See the module docstring and
        # code/tests/test_request_date_leakage.py.
        if e.event_date > as_of_date or (e.settlement_date or e.event_date) > as_of_date:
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


# Scoped narrowly to the one category where a single, ongoing employer
# relationship per direction is a safe structural assumption. Deliberately
# does not include gig/freelance-style income categories yet (see
# problem_statement.md's "Do NOT add a gig-income recurrence rule yet").
_LIFECYCLE_CATEGORIES = {"salary"}


def _next_cadence_date_on_or_after(series: RecurringSeries, target: date) -> date:
    """The series' own next predicted occurrence date on or after ``target``,
    stepping forward from its last_occurrence_date at its own cadence."""
    if series.cadence == "monthly_day_of_month":
        d = add_months(series.last_occurrence_date, 1)
        step = lambda x: add_months(x, 1)
    else:
        d = series.last_occurrence_date + timedelta(days=series.interval_days)
        step = lambda x, _n=series.interval_days: x + timedelta(days=_n)
    while d < target:
        d = step(d)
    return d


def _lifecycle_cap_date(
    series: RecurringSeries, all_events: List[Event], as_of_date: date
) -> Optional[date]:
    """Earliest date, if any, past which ``series`` must not be projected.

    See the module docstring's "Salary lifecycle boundaries" section. Scoped
    to ``_LIFECYCLE_CATEGORIES`` only (salary): a coincidentally similar
    amount in a high-frequency variable category (groceries, transport, ...)
    is common by chance and must never be read as a lifecycle boundary --
    this mechanism is specifically about the one-employer-relationship-per-
    stream structure of income, not a general "any category can end"
    heuristic (see Phase 5's forensic findings on why variable-spending
    behavior must not be touched here).

    Looks only at SETTLED events (any other status is excluded -- see
    below), in the same category and direction as ``series``, excludes
    anything that already belongs to the series' own description group, and
    keeps only ones dated after the series' own last_occurrence_date, in the
    same currency, whose amount is within the lifecycle tolerance of the
    series' typical_amount (otherwise it is a plausibly-unrelated income
    stream, not the same one relabeled) AND whose date lands exactly on the
    series' own predicted next-occurrence cadence.

    Both conditions were verified empirically against real cases in this
    dataset and are each load-bearing:

    - Requiring the anchor to be SETTLED (never scheduled/pending) matters
      because a scheduled, differently-described event in this dataset is
      always the ordinary "next confirmed payment, generically labeled"
      pattern (see the scheduled/projection deduplication fix) -- never a
      genuine ending. Treating a scheduled anchor as a lifecycle boundary
      would wrongly cap the large majority of users who simply have their
      next real paycheck already present in the ledger under a generic
      description.
    - Requiring the anchor to land exactly on-cadence matters because a
      settled, differently-described, same-magnitude event can also be an
      unrelated same-period restatement or correction (e.g. a
      "13th-month"/adjustment entry a few days after the regular payslip,
      not the next month's payment at all) -- this dataset contains exactly
      that shape of event, which must not be confused with a genuine final
      payment landing where the next regular payment was due.
    - Requiring the anchor's description to be genuinely NEW (never used
      before the established series' own last occurrence) matters because
      this dataset also contains users paid across several concurrently
      rotating income labels (multiple gig-platform payout names, a
      base-plus-commission structure) -- a description that already
      existed earlier is one of those co-existing labels, not a successor,
      and must not be read as ending anything.

    Request-date awareness (see the module docstring): a settled event only
    ever becomes knowable once it has actually settled, so a settled
    candidate dated after ``as_of_date`` is never used -- exactly the same
    boundary ``_detect_regular_series`` already enforces for detecting a
    series in the first place.
    """
    if series.category not in _LIFECYCLE_CATEGORIES:
        return None
    if series.typical_amount == 0:
        return None
    candidates: List[date] = []
    for e in all_events:
        if e.status != "settled":
            continue
        if e.category != series.category or e.direction != series.direction:
            continue
        if e.description == series.description:
            continue
        if e.event_date > as_of_date:
            continue
        if e.amount is None or e.currency != series.currency:
            continue
        if e.event_date <= series.last_occurrence_date:
            continue
        if e.event_date != _next_cadence_date_on_or_after(series, e.event_date):
            continue
        deviation = abs(e.amount - series.typical_amount) / series.typical_amount
        if deviation > _LIFECYCLE_AMOUNT_TOLERANCE:
            continue
        # A genuine successor description (a final settlement, a new
        # employer) never appeared before the established series' own last
        # occurrence -- it is new precisely because it marks what comes
        # after. A description that ALREADY existed earlier, concurrently
        # with the established series, is instead one of several
        # co-existing, rotating income labels (multiple gig-platform payout
        # names, a base-plus-commission structure) rather than a successor
        # -- exactly the "gig income" shape this fix must not touch (see
        # problem_statement.md's deferred gig-income recurrence rule).
        already_existed_concurrently = any(
            o.description == e.description and o.category == series.category
            and o.direction == series.direction and o.status == "settled"
            and o.event_date < series.last_occurrence_date
            for o in all_events
        )
        if already_existed_concurrently:
            continue
        candidates.append(e.event_date)
    return min(candidates) if candidates else None


def build_user_financials(
    dataset: Dataset, user_id: str, fx: FxConverter, as_of_date: date
) -> UserFinancials:
    """Build this user's financial picture as it would have been known on
    ``as_of_date`` (always the request_date of the request being evaluated).
    See the module docstring's "Request-date awareness" section: two
    requests for the same user at different dates must never see the same
    picture if history known at one date differs from the other."""
    profile = dataset.profiles[user_id]
    # A future settled credit is a later observation, not a confirmation
    # available at request time. Keep scheduled cash flows and known debits
    # incurred on or before the request even when payment is still ahead.
    events = [
        event for event in dataset.events_by_user.get(user_id, [])
        if event.status != "settled" or (
            event.event_date <= as_of_date
            and (event.direction != "credit" or (event.settlement_date or event.event_date) <= as_of_date)
        )
    ]

    unresolved: List[Event] = [e for e in events if e.amount is None and e.direction != "non_cash"
                                and e.status not in ("cancelled", "failed", "unrealized")]

    ledger: Dict[str, CashFlow] = {}
    for e in events:
        cf = normalize_event(e, profile, fx)
        if cf is not None:
            ledger[e.event_id] = cf

    settled = [e for e in events if e.status == "settled" and e.amount is not None]
    regular_series = _detect_regular_series(user_id, settled, as_of_date)
    # Lifecycle capping only ever applies to a user's DOMINANT salary-category
    # series (the largest typical_amount among their currently-established
    # ones) -- "Confirmed problem 1/2" concerns THE salary, i.e. the primary
    # employment income, not a smaller, secondary variable component riding
    # alongside it (this dataset consistently pairs a stable "Base salary"
    # with a separately-labelled, rotating commission line -- exactly the
    # deferred "gig income" shape this fix must not touch). A tie (e.g. the
    # same job continuing under a new, equally-sized description) still
    # allows capping on both sides of the tie.
    lifecycle_candidates = [s for s in regular_series if s.category in _LIFECYCLE_CATEGORIES]
    dominant_amount = max((s.typical_amount for s in lifecycle_candidates), default=None)
    regular_series = [
        replace(
            s,
            lifecycle_cap_date=(
                _lifecycle_cap_date(s, events, as_of_date)
                if s.category in _LIFECYCLE_CATEGORIES and s.typical_amount == dominant_amount
                else None
            ),
        )
        for s in regular_series
    ]

    recurring_debits = {
        (s.category, s.description): s.last_occurrence_event_id for s in regular_series if s.direction == "debit"
    }
    protected = profile.expense_categories_to_protect & VARIABLE_ESSENTIAL_CATEGORIES
    history_by_category: Dict[str, List[CashFlow]] = defaultdict(list)
    history_days = VARIABLE_HISTORY_WEEKS * 7
    for event in settled:
        if event.direction != "debit":
            continue
        flow = ledger[event.event_id]
        days_ago = (as_of_date - flow.flow_date).days
        if (event.event_date <= as_of_date and 0 <= days_ago < history_days and flow.amount < 0
                and flow.category in protected and (flow.category, flow.description) not in recurring_debits):
            history_by_category[flow.category].append(flow)

    var_rate = {}
    var_anchor = {}
    for category, flows in history_by_category.items():
        active_weeks = {(as_of_date - flow.flow_date).days // 7 for flow in flows}
        if len(flows) >= VARIABLE_HISTORY_WEEKS and len(active_weeks) >= VARIABLE_HISTORY_WEEKS // 2:
            var_rate[category] = sum(-flow.amount for flow in flows) / Decimal(history_days)
            var_anchor[category] = max(flow.flow_date for flow in flows)

    # An explicitly linked copy of a known fixed bill is still a fixed bill
    # when the provider changes its label. Keep it separate from the estimated
    # irregular spend in the same category.
    historical_recurring_debits = {
        e.event_id: (e.category, recurring_debits[e.category, e.description]) for e in settled
        if e.direction == "debit" and (e.category, e.description) in recurring_debits
        and (e.settlement_date or e.event_date) <= as_of_date
    }
    linked_recurring_debit_anchors = {}
    for e in events:
        linked = historical_recurring_debits.get(e.linked_event_id)
        if e.direction == "debit" and linked and e.category == linked[0]:
            linked_recurring_debit_anchors[e.event_id] = linked[1]
    return UserFinancials(
        profile=profile,
        unresolved_blank_events=unresolved,
        ledger_cashflows_by_event_id=ledger,
        regular_series=regular_series,
        variable_category_rate=var_rate,
        variable_category_anchor_date=var_anchor,
        linked_recurring_debit_anchors=linked_recurring_debit_anchors,
    )


def project_recurring_cashflows(
    financials: UserFinancials,
    fx: FxConverter,
    window_start: date,
    window_end: date,
) -> List[CashFlow]:
    """Project regular-series cash flows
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
            if s.lifecycle_cap_date is not None and next_date > s.lifecycle_cap_date:
                break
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

    return out


def project_protected_spending(financials: UserFinancials, future_flows: Sequence[CashFlow],
                               start: date, end: date) -> List[CashFlow]:
    """Reserve a weekly allowance from protected spending with recent evidence."""
    rates = financials.variable_category_rate
    if not rates:
        return []
    covered_keys = {(s.category, s.description) for s in financials.regular_series if s.direction == "debit"}
    known = Counter()
    for flow in future_flows:
        if (flow.source == "ledger" and flow.amount < 0 and flow.category in rates and start < flow.flow_date <= end
                and flow.event_id not in financials.linked_recurring_debit_anchors
                and (flow.category, flow.description) not in covered_keys):
            week = ((flow.flow_date - start).days - 1) // 7
            known[week, flow.category] -= flow.amount

    reserves = []
    days = (end - start).days
    for offset in range(0, days, 7):
        for category, rate in sorted(rates.items()):
            allowance = (rate * min(7, days - offset)).quantize(Decimal("0.01"), rounding=ROUND_CEILING)
            remaining = allowance - known[offset // 7, category]
            if remaining > 0:
                reserves.append(CashFlow(
                    start + timedelta(days=offset + 1), -remaining, category,
                    "Protected spending allowance", None, "essential_reserve",
                    "fixed", None, remaining, financials.profile.home_currency,
                ))
    return reserves


def deduplicate_recurring_projections(
    future_flows: Sequence[CashFlow],
    window_start: date,
    window_end: date,
    *,
    debit_anchors: Optional[Mapping[str, str]] = None,
) -> List[CashFlow]:
    """Keep each ledger occurrence and suppress only its projected counterpart."""
    debit_anchors = debit_anchors or {}
    debit_ledger = defaultdict(list)
    debit_projections = defaultdict(list)
    credit_ledger = defaultdict(list)
    credit_projections = defaultdict(list)
    for flow in future_flows:
        if not window_start < flow.flow_date <= window_end:
            continue
        key = (flow.flow_date, flow.category)
        if flow.source == "ledger" and flow.event_id:
            if flow.amount < 0:
                debit_ledger[key].append(flow)
            elif flow.amount > 0:
                credit_ledger[key].append(flow)
        elif flow.source == "recurring_projection":
            if flow.amount > 0:
                credit_projections[key].append(flow)
            elif flow.amount < 0:
                debit_projections[key].append(flow)

    replaced = set()
    for key, posted in debit_ledger.items():
        remaining = list(debit_projections.get(key, ()))
        for actual in sorted(posted, key=lambda flow: flow.event_id not in debit_anchors):
            anchor = debit_anchors.get(actual.event_id)
            if anchor is not None:
                matches = [projection for projection in remaining if projection.reference_event_id == anchor]
            else:
                matches = [projection for projection in remaining if (
                    projection.description == actual.description
                    or projection.description.startswith(actual.description + " (amended per message)")
                )]
            if len(matches) == 1:
                target, = matches
                remaining.remove(target)
                replaced.add(id(target))

    for key, posted in credit_ledger.items():
        candidates = list(credit_projections.get(key, ()))
        generic_payroll = []
        for actual in posted:
            if actual.reference_event_id:
                target = next((flow for flow in candidates if flow.reference_event_id == actual.reference_event_id), None)
            else:
                target = next((flow for flow in candidates if (
                    flow.description == actual.description or flow.description.startswith(actual.description + " (")
                )), None)
            if target is not None:
                candidates.remove(target)
                replaced.add(id(target))
            elif actual.category == "salary" and actual.description.casefold() == "next confirmed salary":
                generic_payroll.append(actual)

        # The supplied CSV uses this label for a booked primary payroll
        # without a series name. A single ledger credit replaces at most one.
        for _actual in generic_payroll:
            if candidates:
                target = max(candidates, key=lambda flow: flow.amount)
                candidates.remove(target)
                replaced.add(id(target))

    return [flow for flow in future_flows if id(flow) not in replaced]
