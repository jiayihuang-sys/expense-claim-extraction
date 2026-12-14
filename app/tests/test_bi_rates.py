import re
from datetime import date

import pytest

import bi_rates


def test_parse_chart_data_keys_sell_values_by_date():
    r = bi_rates.parse_chart_data({"categories": ["Sep 01, 2026", "Sep 02, 2026", "Sep 03, 2026", "Sep 30, 2026"],
                                   "sell": [14016.61, 13999.39, 14027.85, 14143.4]})
    assert len(r) == 4
    assert r[date(2026, 9, 30)] == 14143.4
    assert r[date(2026, 9, 1)] == 14016.61


def test_parse_chart_data_divides_jpy_by_its_quote_unit():
    r = bi_rates.parse_chart_data({"categories": ["Oct 01, 2026", "Oct 02, 2026"], "sell": [11351.87, 11587.69]}, "JPY")
    assert r[date(2026, 10, 1)] == pytest.approx(113.5187)
    assert r[date(2026, 10, 2)] == pytest.approx(115.8769)


def test_parse_chart_data_keeps_vnd_per_one_unit():
    r = bi_rates.parse_chart_data({"categories": ["Oct 01, 2026"], "sell": [0.69]}, "VND")
    assert r == {date(2026, 10, 1): 0.69}


def test_normalize_currency_applies_alias_and_case():
    assert bi_rates.normalize_currency("rm") == "MYR"
    assert bi_rates.normalize_currency("sgd") == "SGD"


def test_every_supported_code_normalizes_to_itself():
    assert len(bi_rates.SUPPORTED_CURRENCIES) == 26
    for code in bi_rates.SUPPORTED_CURRENCIES:
        assert bi_rates.normalize_currency(code) == code
    assert "IDR" not in bi_rates.SUPPORTED_CURRENCIES
    assert "INR" not in bi_rates.SUPPORTED_CURRENCIES


def test_normalize_currency_refuses_inr_with_manual_rate_text():
    with pytest.raises(bi_rates.UnsupportedCurrency,
                       match=re.escape("Bank Indonesia Kurs Transaksi does not quote 'inr'; enter its rate manually.")):
        bi_rates.normalize_currency("inr")
    assert issubclass(bi_rates.UnsupportedCurrency, ValueError)


def test_apply_rule_takes_the_highest_daily_rate():
    assert bi_rates.RATE_RULE == "max"
    assert bi_rates.apply_rule({date(2026, 9, 1): 1.0, date(2026, 9, 2): 3.0}) == 3.0


def test_apply_rule_avg_takes_the_mean(monkeypatch):
    monkeypatch.setattr(bi_rates, "RATE_RULE", "avg")
    assert bi_rates.apply_rule({date(2026, 9, 1): 1.0, date(2026, 9, 2): 3.0}) == 2.0


def test_rate_rule_text_names_the_rule():
    assert bi_rates.RATE_RULE_TEXT == {
        "max": "Bank Indonesia Kurs Transaksi, Sell, highest daily rate in the claim month",
        "avg": "Bank Indonesia Kurs Transaksi, Sell, average of the claim month's daily rates",
    }
