"""Claim month and currency conversion rules, on top of Bank Indonesia's Sell rates."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Callable

import bi_rates

DEFAULT_TARGET_CURRENCY = "SGD"

_MONTH = re.compile(r"^\d{4}-\d{2}$")


def claim_month(dates: list[str | None]) -> str:
    """The month most receipts fall in, as YYYY-MM; a tie goes to the later month; "" when none is usable."""
    months = Counter(m for m in ((d or "")[:7] for d in dates) if _MONTH.match(m))
    if not months:
        return ""
    return max(months.items(), key=lambda item: (item[1], item[0]))[0]


def _is_idr(currency: str | None) -> bool:
    return str(currency or "").strip().upper() == "IDR"


def convert(amount: float, source_currency: str, year: int, month: int,
            target_currency: str = DEFAULT_TARGET_CURRENCY,
            rate_lookup: Callable[[str, int, int], float] | None = None) -> float:
    """``amount`` in ``source_currency`` expressed in ``target_currency``, crossed through IDR, unrounded.

    ``rate_lookup(code, year, month)`` gives IDR per 1 unit; it defaults to bi_rates.monthly_sell_rate,
    looked up at call time.
    """
    lookup = rate_lookup or bi_rates.monthly_sell_rate
    if _is_idr(source_currency):
        amount_in_idr = amount
    else:
        amount_in_idr = amount * lookup(bi_rates.normalize_currency(str(source_currency).strip()), year, month)
    if _is_idr(target_currency):
        return amount_in_idr
    return amount_in_idr / lookup(bi_rates.normalize_currency(str(target_currency).strip()), year, month)


def code(currency: str | None) -> str:
    """The currency code as the rate table names it: stripped, upper-case, aliases applied."""
    if currency is None:
        return ""
    c = str(currency).strip().upper()
    return bi_rates.ALIASES.get(c, c)


def rate_per_target(currency: str, target: str, year: int, month: int) -> float:
    """Units of ``currency`` per 1 unit of ``target``: the divisor the claim file uses."""
    if code(currency) == code(target):
        return 1.0

    def bi(c: str) -> float:
        return 1.0 if code(c) == "IDR" else bi_rates.monthly_sell_rate(code(c), year, month)

    return bi(target) / bi(currency)
