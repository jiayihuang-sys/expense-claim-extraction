"""Claim month and currency conversion rules, on top of Bank Indonesia's Sell rates."""
from __future__ import annotations

import re
from collections import Counter

DEFAULT_TARGET_CURRENCY = "SGD"

_MONTH = re.compile(r"^\d{4}-\d{2}$")


def claim_month(dates: list[str | None]) -> str:
    """The month most receipts fall in, as YYYY-MM; a tie goes to the later month; "" when none is usable."""
    months = Counter(m for m in ((d or "")[:7] for d in dates) if _MONTH.match(m))
    if not months:
        return ""
    return max(months.items(), key=lambda item: (item[1], item[0]))[0]
