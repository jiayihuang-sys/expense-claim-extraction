"""Bank Indonesia Kurs Transaksi Sell rates, per currency and month.

Bank Indonesia publishes no API, so the daily series is read from its page with
Playwright (see docs/adr/0001-bank-indonesia-rates-via-browser-and-json-cache.md).
Rates are IDR per 1 unit of the currency.
"""
from __future__ import annotations

from datetime import date, datetime

SUPPORTED_CURRENCIES = {
    "AED", "AUD", "BND", "CAD", "CHF", "CNH", "CNY", "DKK", "EUR", "GBP",
    "HKD", "JPY", "KRW", "KWD", "LAK", "MYR", "NOK", "NZD", "PGK", "PHP",
    "SAR", "SEK", "SGD", "THB", "USD", "VND",
}
ALIASES = {"RM": "MYR"}        # the template's currency dropdown offers RM
QUOTE_UNITS = {"JPY": 100}     # Bank Indonesia quotes JPY per 100 yen

RATE_RULE = "max"
RATE_RULE_TEXT = {
    "max": "Bank Indonesia Kurs Transaksi, Sell, highest daily rate in the claim month",
    "avg": "Bank Indonesia Kurs Transaksi, Sell, average of the claim month's daily rates",
}


class UnsupportedCurrency(ValueError):
    """Bank Indonesia's Kurs Transaksi does not quote this currency."""


def normalize_currency(currency: str) -> str:
    code = str(currency).upper()
    code = ALIASES.get(code, code)
    if code not in SUPPORTED_CURRENCIES:
        raise UnsupportedCurrency(
            f"Bank Indonesia Kurs Transaksi does not quote '{currency}'; enter its rate manually.")
    return code


def parse_chart_data(data: dict, code: str = "") -> dict[date, float]:
    """Turns the chart's categories and Sell values into IDR per 1 unit, keyed by day."""
    unit = QUOTE_UNITS.get(code, 1)
    return {datetime.strptime(c, "%b %d, %Y").date(): float(v) / unit
            for c, v in zip(data["categories"], data["sell"])}


def apply_rule(rates: dict[date, float]) -> float:
    values = list(rates.values())
    if RATE_RULE == "avg":
        return sum(values) / len(values)
    return max(values)
