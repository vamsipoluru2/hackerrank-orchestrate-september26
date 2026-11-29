"""Exact settlement-date conversion using the supplied directed quotes."""

from datetime import date
from decimal import Decimal

from data_loader import ExchangeRate


class MissingExchangeRate(ValueError):
    def __init__(self, from_currency: str, to_currency: str, on_date: date | None,
                 event_id: str | None = None):
        self.path = f"events.{event_id}.settlement_date_fx" if event_id else "exchange_rates"
        when = f" on {on_date.isoformat()}" if on_date else " because the settlement date is missing"
        super().__init__(f"Missing required exchange rate from {from_currency} to {to_currency}{when}.")


class FxConverter:
    def __init__(self, rates: list[ExchangeRate]):
        self._quotes = {(r.rate_date, r.from_currency, r.to_currency): r.rate for r in rates}

    def get_rate(self, from_currency: str, to_currency: str, on_date: date | None, *,
                 event_id: str | None = None) -> Decimal:
        if from_currency == to_currency:
            return Decimal(1)
        rate = self._quotes.get((on_date, from_currency, to_currency))
        if rate is None or rate <= 0:
            raise MissingExchangeRate(from_currency, to_currency, on_date, event_id)
        return rate

    def convert(self, amount: Decimal, from_currency: str, to_currency: str, on_date: date | None, *,
                event_id: str | None = None) -> Decimal:
        return amount * self.get_rate(from_currency, to_currency, on_date, event_id=event_id)
