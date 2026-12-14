import re
import sys
import types
from datetime import date
from unittest.mock import MagicMock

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


REAL_FETCH = bi_rates.fetch_daily_sell_rates


def _fake_playwright(monkeypatch, chart):
    """A stand-in playwright.sync_api whose page returns ``chart`` from the Highcharts script."""
    sp = MagicMock()
    p = sp.return_value.__enter__.return_value
    page = p.chromium.launch.return_value.new_page.return_value
    page.evaluate.side_effect = lambda script, *a, **k: chart if "Highcharts" in script else None
    mod = types.ModuleType("playwright.sync_api")
    mod.sync_playwright = sp
    monkeypatch.setitem(sys.modules, "playwright", types.ModuleType("playwright"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", mod)
    return p


def test_fetch_reads_sell_series_from_the_installed_chrome(monkeypatch):
    p = _fake_playwright(monkeypatch, {"categories": ["Sep 01, 2026"], "sell": [14016.61]})
    assert REAL_FETCH("sgd", 2026, 9) == {date(2026, 9, 1): 14016.61}
    p.chromium.launch.assert_called_once_with(channel="chrome", headless=False)
    page = p.chromium.launch.return_value.new_page.return_value
    page.goto.assert_called_once_with(
        "https://www.bi.go.id/en/statistik/informasi-kurs/transaksi-bi/Default.aspx",
        wait_until="networkidle", timeout=30_000)
    page.select_option.assert_called_once_with(
        "#ctl00_ctl51_g_77b72e89_2f08_4fc3_9f8f_abc02ffe7737_ctl00_ddlmatauang1", label="SGD")
    p.chromium.launch.return_value.close.assert_called_once()


def test_fetch_without_chart_raises_and_closes_browser(monkeypatch):
    p = _fake_playwright(monkeypatch, None)
    with pytest.raises(RuntimeError, match=re.escape(
            "Bank Indonesia's page returned no chart for SGD 2026-09; "
            "its page structure may have changed since this module was written.")):
        REAL_FETCH("SGD", 2026, 9)
    p.chromium.launch.return_value.close.assert_called_once()


def test_fetch_closes_browser_when_the_page_fails(monkeypatch):
    p = _fake_playwright(monkeypatch, None)
    p.chromium.launch.return_value.new_page.return_value.goto.side_effect = TimeoutError("page timed out")
    with pytest.raises(TimeoutError):
        REAL_FETCH("SGD", 2026, 9)
    p.chromium.launch.return_value.close.assert_called_once()
