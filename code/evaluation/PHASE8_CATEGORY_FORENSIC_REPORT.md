# Phase 8 — Category-level aggregation forensic report

**Status: analysis only. No production file was modified.** Every number
below comes from either (a) direct queries against
`dataset/financial_events.csv`, or (b) a read-only harness that calls the
real, unmodified production pipeline (`build_user_financials` →
`project_recurring_cashflows` → `apply_facts_to_flows` →
`deduplicate_recurring_projections` → `build_timeline` →
`amount_safe_to_pay`) and injects a candidate rule's synthetic reservation
as an extra `CashFlow`, never by editing `events.py`/`facts.py`/`simulate.py`
themselves. Recurrence threshold, salary lifecycle logic, B1/B2, FX, plan
ranking, spending-change semantics, validation, and the LLM/VLM boundary
were not touched and were not exercised differently than in the current
baseline.

## 1. Baseline (re-confirmed fresh)

83/83 tests pass, 250/250 fleet rows execute. 25-sample field accuracy:
`amount_safe_to_pay` 4/25, `affordability_status` 19/25,
`recommended_payment_method` 21/25, `payment_plan` 17/25,
`earliest_date_for_full_payment` 12/25, `spending_changes_needed` 22/25,
full-row 4/25 (`request_01`, `request_09`, `request_12`, `request_16`). All
21 `amount_safe_to_pay` mismatches are over-optimistic, matching Phase 7.

## 2. Category-level statistics (all 21 mismatches)

For every mismatch, groceries/transport/dining/shopping/entertainment were
profiled by category (not description): transaction count, distinct
description count, active months, monthly totals, median/mean monthly
spend, 60-day recent spend, coefficient of variation, longest gap, days
since last transaction. Full per-sample tables were generated; the
structural pattern is consistent and sharp:

- **`shopping` and `entertainment` show exactly 1 distinct description in
  every single mismatch** (5 occurrences, 31-day cadence) — these are
  *already* detected and projected by the existing per-description
  `_detect_regular_series` rule. Direct confirmation: in every mismatch
  where the binding window includes a shopping/entertainment flow, its
  source is `recurring_projection(series)` or a real ledger `pending`
  row — never absent due to fragmentation. **Category-level aggregation has
  nothing to add here; these categories are not the problem.**
- **`groceries`, `transport`, `dining` consistently show 5–8 distinct
  descriptions**, 5–7 active months, 13–36 transactions, and — critically —
  **coefficients of variation mostly in the 0.05–0.42 range**, i.e. the
  *category-level monthly total* is materially more stable than any single
  fragmented description within it. This is the concrete basis for the
  hypothesis under test: pooling by category (not description) exposes a
  signal individual descriptions cannot reach the 3-occurrence threshold on
  their own.

## 3. Per-sample analysis: does the aggregate predict the true gap?

For each of the 21 mismatches, the groceries+transport+dining aggregate
(descriptions already covered by a detected series excluded, matching
`events.py`'s own `covered_keys` convention) was projected forward at
`days_to_binding` and compared against the actual ground-truth delta, using
three different summary formulas:

| request | Δ | days | mean/full-history ratio | median-monthly ratio | recent-60d ratio |
|---|---|---|---|---|---|
| request_02 | 359,587.71 | 9 | 7.37x | 6.78x | 7.82x |
| request_03 | 173,192.66 | 11 | 1.84x | 1.82x | 2.11x |
| request_04 | 4,291,200.00 | 9 | 0.88x | 0.86x | 0.95x |
| request_05 | 3,043.66 | 90 | 3.22x | 3.06x | 2.88x |
| request_06 | 17.10 | 10 | 8.67x | 8.80x | 8.41x |
| request_07 | 10,909.97 | 15 | 1.18x | 1.10x | 1.12x |
| request_08 | 93.92 | 64 | 12.28x | 11.65x | 11.81x |
| request_10 | 254,000.00 | 90 | 1.00x | 0.91x | 1.04x |
| request_11 | 599,355.00 | 11 | 4.72x | 4.83x | 4.46x |
| request_13 | 508.20 | 7 | 0.33x | 0.30x | 0.26x |
| request_14 | 45.81 | 10 | 3.14x | 3.09x | 3.47x |
| request_15 | 101.19 | 7 | 0.96x | 0.88x | 0.73x |
| request_17 | 30,750.42 | 12 | 0.86x | 0.82x | 0.91x |
| request_18 | 323.90 | 4 | 0.23x | 0.20x | 0.21x |
| request_19 | 10,840.00 | 10 | 0.75x | 0.73x | 0.72x |
| request_20 | 18,098.91 | 6 | 0.19x | 0.16x | 0.16x |
| request_21 | 31.05 | 9 | 3.02x | 2.96x | 2.75x |
| request_22 | 23.81 | 9 | 2.27x | 2.13x | 2.32x |
| request_23 | 2,352.89 | 7 | 0.92x | 0.81x | 0.78x |
| request_24 | 6,434.00 | 9 | 0.87x | 0.83x | 0.90x |
| request_25 | 3,979,431.34 | 8 | 0.71x | 0.68x | 0.73x |

**Aggregate statistics across all 21:**

| formula | min | max | median | stdev |
|---|---|---|---|---|
| mean/full-history | 0.19x | 12.28x | 1.00x | 3.10 |
| median-monthly | 0.16x | 11.65x | 0.91x | 3.00 |
| recent-60-day | 0.16x | 11.81x | 1.04x | 3.04 |

**The three formulas are statistically indistinguishable.** Switching from
mean to median to a recent-window rate changes the variance by at most 3%
— none of them meaningfully tighten the spread. This is direct evidence for
§10's question: the unpredictability is not an artifact of *which summary
statistic* is used, it is inherent to *which users* need how much
reservation in their specific window — a property no formula choice fixes.

**Future dates that would need reservation** (where each candidate's
periodic lump lands): every 30 days from `request_date`, i.e. for a 9-day
binding window (the median across mismatches) the very first 30-day lump
almost always lands *after* the binding checkpoint — meaning any of these
formulas, projected on a calendar-month cadence, frequently reserves
nothing at all inside the actual binding window, and the "fit" numbers
above are dominated by whichever transactions happen to fall inside days
1–`days_to_binding`, which is exactly the quantity irreducible per-user
timing noise governs.

## 4. Structural-pattern search: can any observable feature predict fit quality?

Three samples share **identical** category-level features
(`groceries+transport+dining`: 65 total transactions, 7 active months, 14-day
longest gap) — `request_04`, `request_08`, `request_13` — yet their
mean-formula ratios are **0.88x, 12.28x, and 0.33x respectively**: a
37x spread among structurally indistinguishable users. This directly rules
out candidates **A (active-month threshold)** and **B (minimum transaction
count)** as gates: the samples with the *most* historical evidence show
exactly the same wild variance as those with less. A companion check from
Phase 7 (median transaction-gap density) was re-confirmed here and shows
the same non-discrimination. No feature computed in this investigation
(transaction count, active months, coefficient of variation, longest gap,
recency) separates the "close to 1.0x" samples from the "wildly off"
samples.

## 5. Candidate rules actually tested (production pipeline, not back-of-envelope)

Per the instruction not to blindly grid-search, only rules with a concrete
dataset justification were run through the real pipeline:

- **Candidate CAT-1** (the best-justified configuration): median-monthly
  formula (§3's slightly-tighter formula) + evidence gate (≥15 transactions
  AND ≥6 active months per category — a real, non-arbitrary bar matching
  the density most mismatches already exceed) + capped at the category's
  own historical maximum single-month total (candidate **E**, to bound
  worst-case overshoot) + projected as one lump every 30 days (candidates
  **A**, **B**, **C**, **E** combined).
- **Candidate CAT-1-half**: identical, with the reservation amount
  dampened to 50% (a direct test of whether a gentler dial avoids the
  failure mode found in CAT-1, rather than merely delaying it).
- Candidate **D** (recent-window) and candidate **F**
  (request-date-relative density gating) were evaluated analytically in
  §3–4 and rejected before a full pipeline run was justified, since neither
  changed the fundamental variance or gave a usable predictive feature.

## 6. Sensitivity results — Candidate CAT-1 (25 samples)

| | count |
|---|---|
| improved (numerically closer to truth) | 2 (`request_05`, `request_10`) |
| regressed (numerically further from truth) | 2 (`request_01`, `request_08`) |
| unchanged | 21 |

Detail:

- `request_01` — **previously exactly correct** (`amount_safe_to_pay` =
  `25256` = `requested_amount`, one of only 4 full-row-correct samples in
  the entire baseline) — regresses to `11131.87` under CAT-1. This user's
  true headroom is already large enough that the ground truth needs *zero*
  additional groceries/transport/dining reservation; CAT-1 cannot tell
  "this user's fragmented spend is already immaterial to their true
  headroom" from "this user is under-reserved," so it subtracts a
  reservation regardless and breaks a previously-perfect answer.
- `request_08` — was under-optimistic by only `93.92` (9.4% of the
  requested amount); CAT-1 overshoots it all the way to `0.00`
  (`amount_safe_to_pay` clamped at the floor), a *worse* absolute error
  than the original mismatch.
- `request_05` and `request_10` move numerically closer to truth but do
  **not** reach it (`request_05`: `3780.66` → `0.00` against a truth of
  `737` — now wrong in the *opposite* direction, an artifact of the same
  floor-clamping; `request_10`: `266700.00` → `225328.76` against a truth
  of `12700` — still off by 225,328.76, 94.4% of the original gap).

**Net effect on the `amount_safe_to_pay` field count: 3/25 or 4/25**
depending on rounding at the margins — no clear improvement, and a
previously-perfect sample is now wrong.

**Candidate CAT-1-half** (50% dampened): `request_01` still regresses
(`25256` → `18372.03`), `request_08` still overshoots to `0.00`. Dampening
the strength delays but does not eliminate the failure mode — confirming
this is a **selection problem** (the rule cannot tell which users need a
reservation at all), not a **calibration problem** (the rule needs a better
multiplier).

## 7. Fleet impact (250 requests, Candidate CAT-1)

| | baseline | candidate |
|---|---|---|
| rows changed | — | 27 / 250 (10.8%) |
| `amount_safe_to_pay == 0` | 3 | **15** |

15 of the 27 changed rows (56%) are driven all the way to
`amount_safe_to_pay = 0`, several from previously large, clearly-affordable
amounts (`request_78`: 50,200 → 0; `request_123`: 4,076,000 → 0;
`request_114`: 65,300 → 0). Even though this candidate is gated far more
conservatively than Phase 5's uncapped, ungated C1–C3 candidates (10.8% of
users touched here vs. essentially all users there), among the users it
*does* touch, the failure rate and severity are the same qualitative shape:
indiscriminate zero-headroom overcorrection.

## 8. Comparison against previously-rejected broad aggregate approaches (Phase 5)

| | Phase 5 C1 (full-history rate, ungated) | Phase 8 CAT-1 (median, evidence-gated, capped) |
|---|---|---|
| 25-sample `amount_safe_to_pay` | 0/25 | ~3-4/25 (no net gain; breaks 1 previously-correct sample) |
| fleet `not_affordable` | 47→124/250 | not separately re-measured (zero-headroom proxy used instead, see below) |
| fleet zero-headroom | 3.2%→15.2% | 1.2%→6.0% (3→15 of 250) |
| rows touched fleet-wide | effectively all | 27/250 (10.8%) |

Gating and capping successfully **shrink the blast radius** (27 rows vs.
effectively the whole fleet) but do **not** change the *shape* of the
failure: among the rows it touches, the zero-headroom rate still increases
5x, and it still breaks a sample that was previously exactly right. Scoping
the aggregate by category rather than applying it to every user is a real,
measurable improvement in restraint — but it is evidence of a smaller
version of the *same* defect, not a different one.

## 9. Strongest structural finding

**The current baseline is already exactly correct for a nontrivial share of
users (4/25 samples, and most of the 250-fleet's `affordable_now` rows) for
whom fragmented groceries/transport/dining spend is genuinely immaterial to
their true headroom in their specific request window.** Any category-level
reservation rule — regardless of formula, gating, or cap — has no way to
distinguish these users from the ones who are genuinely under-reserved,
because the two groups are structurally identical on every feature
measured here (transaction count, active months, variance, recency,
density). This is the same conclusion Phase 5 and Phase 7 reached from
different angles (formula variance, per-sample ratio spread); this phase
adds the sharpest version of it yet: **three samples with byte-identical
category-level evidence produce a 37x spread in how well any aggregate
formula fits them**, and a full-pipeline test confirms this is not a
theoretical concern — it breaks a real, previously-correct answer at the
first attempt.

## 10. Is category-level aggregation a genuinely new signal, or the same rejected heuristic?

**The same rejected heuristic, in a more restrained form.** Pooling by
category instead of by description does surface a real fact (§2: the
category-level total is less noisy than any one fragmented description),
but the decision this system actually needs — *how much of that category
total will genuinely recur inside this specific user's specific forecast
window* — is not answered by category-level pooling any better than it was
answered by dataset-wide pooling in Phase 5. The formula-invariance result
in §3 and the identical-features-different-outcomes result in §4 are direct
evidence of this: if category-level pooling were a materially different
signal, changing the formula or restricting to well-evidenced categories
should have narrowed the ratio spread. It did not (3% at best).

## 11. Rejected hypotheses (this phase)

| hypothesis | evidence | verdict |
|---|---|---|
| Category-level aggregation exposes a materially different/tighter signal than description-level pooling | Formula-invariance (§3): mean/median/recent-window ratio spread is statistically identical (0.16x-12.28x vs 0.16x-11.81x vs 0.19x-12.28x) | Rejected |
| Active-month threshold (A) / minimum transaction count (B) as reliability gates | Three samples with identical (65 txn, 7 months, 14-day gap) evidence show a 37x fit-quality spread (§4) | Rejected |
| Capping at historical max month (E) prevents fleet damage | Fleet zero-headroom still increases 5x (3→15) among only the 27 gated rows (§7) | Rejected as sufficient safeguard |
| Dampening the reservation strength (a softer form of E) avoids the sample-level regression | `request_01` still regresses at 50% strength (§6) — the defect is a selection problem, not a calibration problem | Rejected |
| Recent-window (D) or density-based (F) gating improves reliability | Recent-60d ratio spread matches mean/median (§3); density (longest-gap) does not separate good from bad fits (§4, and re-confirms Phase 7's identical finding) | Rejected |

## 12. Recommendation

**C — do not implement category-level aggregation.** This is not a
close call: the best-justified, most conservatively-gated and capped
version of this hypothesis, tested through the real production pipeline
against both the 25 samples and the 250-request fleet, breaks a previously
exactly-correct sample, fails to actually reach ground truth for either
sample it numerically improves, and increases the fleet's zero-headroom
rate 5x among the rows it touches. Every angle tested (formula choice,
evidence gating, capping, dampening) shrinks the blast radius of the
already-rejected Phase 5 approach without changing its fundamental failure
mode: the two categories of user this dataset actually contains — "already
correctly headroom-constrained without any category reservation" and
"genuinely needs one" — are not separable by any feature measured across
21 real mismatches and a 250-request fleet check.

No production code was changed. B1/B2, the salary lifecycle mechanism, FX,
plan ranking, spending-change semantics, validation, and the LLM/VLM
security boundary were not touched and were confirmed unaffected by every
harness run in this investigation.
