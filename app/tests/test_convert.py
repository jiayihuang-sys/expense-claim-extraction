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


STUB_RATES = {"SGD": 14143.4, "MYR": 4436.59, "USD": 18087.99}


@pytest.fixture
def stub():
    calls = []

    def lookup(code, year, month):
        assert (year, month) == (2026, 9)
        calls.append(code)
        return STUB_RATES[code]

    lookup.calls = calls
    return lookup


def test_convert_myr_and_rm_to_sgd_through_idr(stub):
    myr = convert.convert(100, "MYR", 2026, 9, rate_lookup=stub)
    assert myr == pytest.approx(100 / 3.187898814, rel=1e-9)
    assert myr == pytest.approx(31.3686242, rel=1e-8)
    assert convert.convert(100, "RM", 2026, 9, rate_lookup=stub) == myr


def test_convert_idr_source_and_idr_target(stub):
    assert convert.convert(1_000_000, "IDR", 2026, 9, rate_lookup=stub) == pytest.approx(1_000_000 / 14143.4, rel=1e-9)
    assert convert.convert(100, "USD", 2026, 9, target_currency="IDR", rate_lookup=stub) == pytest.approx(1_808_799.0)


def test_convert_idr_to_idr_makes_no_lookup(stub):
    assert convert.convert(5, "idr", 2026, 9, target_currency=" idr ", rate_lookup=stub) == 5
    assert stub.calls == []


def test_convert_inr_raises_unsupported_currency(stub):
    with pytest.raises(bi_rates.UnsupportedCurrency):
        convert.convert(100, "INR", 2026, 9, rate_lookup=stub)


def test_convert_defaults_to_the_bank_indonesia_monthly_rate(monkeypatch):
    monkeypatch.setattr(bi_rates, "monthly_sell_rate", lambda code, year, month: STUB_RATES[code])
    assert convert.convert(100, "MYR", 2026, 9) == pytest.approx(100 / 3.187898814, rel=1e-9)


def test_rate_per_target_from_committed_cache():
    assert convert.rate_per_target("SGD", "SGD", 2026, 9) == 1.0
    assert convert.rate_per_target("IDR", "SGD", 2026, 9) == 14143.4
    myr = convert.rate_per_target("MYR", "SGD", 2026, 9)
    assert myr == pytest.approx(3.187898814, rel=1e-6)
    assert convert.rate_per_target("USD", "SGD", 2026, 9) == pytest.approx(0.7819221483, rel=1e-6)
    assert convert.rate_per_target("RM", "SGD", 2026, 9) == myr


def test_same_currency_rate_makes_no_lookup(monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("monthly_sell_rate was called")

    monkeypatch.setattr(bi_rates, "monthly_sell_rate", refuse)
    assert convert.rate_per_target("rm", "MYR", 2026, 9) == 1.0
    assert convert.rate_per_target("idr", "IDR", 2026, 9) == 1.0


def test_code_strips_upper_cases_and_applies_aliases():
    assert convert.code(None) == ""
    assert convert.code(" rm ") == "MYR"
    assert convert.code("sgd") == "SGD"


def test_reimbursement_in_idr_for_october_myr_receipt():
    sgd = convert.convert(55, "MYR", 2026, 10)
    assert sgd == pytest.approx(55 * 4488.46 / 14257.56, rel=1e-12)
    assert round(sgd, 4) == 17.3147
    idr = sgd * convert.rate_per_target("IDR", "SGD", 2026, 10)
    assert round(idr, 2) == 246_865.30
    assert idr == pytest.approx(convert.convert(55, "MYR", 2026, 10, target_currency="IDR"), rel=1e-9)
