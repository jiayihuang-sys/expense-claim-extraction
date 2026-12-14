import pytest

import bi_rates
import convert


def test_claim_month_takes_most_common_month():
    assert convert.claim_month(["2026-09-30", "2026-09-12", "2026-10-02"]) == "2026-09"
    assert convert.claim_month([f"2026-09-{d % 30 + 1:02d}" for d in range(48)] + ["2026-10-01"] * 6) == "2026-09"


def test_claim_month_tie_goes_to_the_later_month():
    assert convert.claim_month(["2026-09-30", "2026-10-02"]) == "2026-10"


def test_claim_month_skips_empty_and_malformed_dates():
    assert convert.claim_month(["", None, "2026-1"]) == ""
    assert convert.claim_month([]) == ""
    assert convert.claim_month(["2026-09-30T10:00:00", None, "bad"]) == "2026-09"
