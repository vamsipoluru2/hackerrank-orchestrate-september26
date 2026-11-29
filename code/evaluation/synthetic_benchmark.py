"""Train and score a local message classifier, and check the payment simulator."""
from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from itertools import product
import math
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from events import CashFlow
from simulate import build_timeline, is_payment_schedule_safe


# The two columns use disjoint message templates. Amount changes alone would
# create near-duplicates and overstate accuracy.
MESSAGES = {
    "salary": (
        ("Payroll confirms your salary of {amount} on {day}.",
         "Your salary payment {amount} is scheduled for {day}.",
         "HR approved base salary of {amount}, due {day}."),
        ("Payroll deposit {amount} posts on {day}.",
         "Payday moved to {day}; base pay remains {amount}."),
    ),
    "uncertain_credit": (
        ("Your refund of {amount} is pending until {day}.",
         "Bonus {amount} is awaiting approval until {day}.",
         "Expected commission {amount} is unconfirmed as of {day}."),
        ("Refund {amount} is awaiting processing as of {day}.",
         "A bonus of {amount} might be cleared on {day}."),
    ),
    "expense": (
        ("Your utility bill for {amount} is due {day}.",
         "Rent of {amount} will be debited on {day}.",
         "A grocery payment of {amount} is scheduled for {day}."),
        ("Your rent bill has a balance of {amount}, payable {day}.",
         "Utility payment {amount} will be collected on {day}."),
    ),
    "cancelled": (
        ("Your payment of {amount} for {day} was cancelled.",
         "Merchant cancelled the {amount} debit on {day}.",
         "The charge for {amount} has been reversed as of {day}."),
        ("The {day} debit for {amount} is cancelled.",
         "The reversed charge of {amount} won't settle on {day}."),
    ),
    "irrelevant": (
        ("Your newsletter subscription updates on {day}.",
         "Thanks for joining the webinar on {day}.",
         "This reminder is about a team meeting on {day}."),
        ("The team webinar starts on {day}.",
         "Join our newsletter meeting on {day}."),
    ),
}


def examples(split, variants):
    return [(label, text.format(amount=110 + 17 * index, day=f"May {index + 1}"))
            for label, templates in MESSAGES.items() for text in templates[split]
            for index in range(variants)]


def words(message):
    return re.findall(r"[a-z]+", message.lower())


class MessageClassifier:
    """Multinomial naïve Bayes fitted on token counts."""

    def __init__(self, rows):
        self.counts = {label: Counter() for label in MESSAGES}
        self.documents = Counter()
        for label, message in rows:
            self.counts[label].update(words(message))
            self.documents[label] += 1
        self.vocabulary = set().union(*(set(counts) for counts in self.counts.values()))
        self.totals = {label: sum(counts.values()) for label, counts in self.counts.items()}

    def predict(self, message):
        tokens = [token for token in words(message) if token in self.vocabulary]
        scores = {label: math.log(self.documents[label]) + sum(
            math.log((counts[token] + 1) / (self.totals[label] + len(self.vocabulary)))
            for token in tokens) for label, counts in self.counts.items()}
        return max(scores, key=scores.get)


def reference_safe(opening, reserve, flows, payments, debit_first):
    """Reference implementation scans each day, including payment-only days."""
    if opening < reserve:
        return False
    balance = opening
    for day in range(91):
        entries = [amount for offset, amount in flows if offset == day]
        if debit_first:
            balance += sum(amount for amount in entries if amount < 0)
            if balance < reserve:
                return False
            balance += sum(amount for amount in entries if amount > 0)
        else:
            balance += sum(entries)
        balance -= sum(amount for offset, amount in payments if offset == day)
        if balance < reserve:
            return False
    return True


def finance_cases():
    rng = random.Random(1702)
    base = date(2026, 1, 1)
    matched = unsafe = count = 0
    for debit_first, horizon_payment, reserve in product((False, True), (10, 40, 90), (0, 20, 50)):
        for _ in range(100):
            opening = rng.randrange(0, 200)
            flows = [(rng.choice((3, 8, 15, 40)), rng.randrange(-60, 90)) for _ in range(rng.randrange(5))]
            payments = [(0, rng.randrange(1, 80)), (horizon_payment, rng.randrange(1, 160))]
            dated_flows = [CashFlow(base + timedelta(days=offset), Decimal(amount), "test",
                                    "Synthetic", None, "ledger", "fixed", None, Decimal(abs(amount)), "USD")
                           for offset, amount in flows]
            timeline = build_timeline(base, Decimal(opening), Decimal(reserve), dated_flows,
                                      debits_before_credits=debit_first)
            expected = reference_safe(opening, reserve, flows, payments, debit_first)
            actual = is_payment_schedule_safe(timeline, [(base + timedelta(days=offset), Decimal(amount))
                                                          for offset, amount in payments])
            count += 1
            matched += expected == actual
            unsafe += actual and not expected
    return count, matched, unsafe


def main():
    training, held_out = examples(0, 20), examples(1, 10)
    model = MessageClassifier(training)
    outcomes = Counter((label, model.predict(message)) for label, message in held_out)
    print(f"Training: {len(training)} messages from 15 templates")
    print(f"Held out: {len(held_out)} messages from 10 different templates")
    print(f"Message intent accuracy: {sum(outcomes[label, label] for label in MESSAGES)}/{len(held_out)}")
    for label in MESSAGES:
        correct = outcomes[label, label]
        predicted = sum(n for (_, guess), n in outcomes.items() if guess == label)
        actual = sum(n for (truth, _), n in outcomes.items() if truth == label)
        print(f"  {label}: precision {correct}/{predicted}, recall {correct}/{actual}")
    count, matched, unsafe = finance_cases()
    print(f"Financial simulator: {matched}/{count} match, {unsafe} unsafe approvals")
    return int(matched != count)


if __name__ == "__main__":
    raise SystemExit(main())
