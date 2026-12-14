import json
import re
import sys
import threading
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


def _stub_fetch(monkeypatch, rate=14100.0):
    calls = []

    def fetch(currency, year, month, headless=False):
        calls.append((currency, year, month))
        return {date(year, month, 1): rate} if rate is not None else {}

    monkeypatch.setattr(bi_rates, "fetch_daily_sell_rates", fetch)
    return calls


def _pin(monkeypatch, cache_path, today):
    monkeypatch.setattr(bi_rates, "CACHE_PATH", cache_path)
    monkeypatch.setattr(bi_rates, "_today", lambda: today)


def test_monthly_rate_from_committed_cache_without_fetch():
    assert bi_rates.monthly_sell_rate("SGD", 2026, 9) == 14143.4
    assert bi_rates.monthly_sell_rate("RM", 2026, 9) == 4436.59
    assert bi_rates.monthly_sell_rate("USD", 2026, 10) == 18273.92
    myr = bi_rates.daily_sell_rates("MYR", 2026, 9)
    assert len(myr) == 22
    assert next(iter(myr)) == date(2026, 9, 1)
    assert list(myr) == sorted(myr)
    assert isinstance(myr[date(2026, 9, 7)], float) and myr[date(2026, 9, 7)] == 4385.0


def test_closed_month_is_fetched_once_and_written_to_disk(monkeypatch, tmp_path):
    calls = _stub_fetch(monkeypatch)
    _pin(monkeypatch, tmp_path / "cache.json", date(2026, 12, 14))
    for c in ("SGD", "sgd", "SGD"):
        assert bi_rates.daily_sell_rates(c, 2026, 9) == {date(2026, 9, 1): 14100.0}
    assert len(calls) == 1
    assert json.loads(bi_rates.CACHE_PATH.read_text()) == {"SGD:2026-09": {"2026-09-01": 14100.0}}
    bi_rates._memory_cache.clear()
    assert bi_rates.daily_sell_rates("SGD", 2026, 9) == {date(2026, 9, 1): 14100.0}
    assert len(calls) == 1


def test_closed_month_write_keeps_other_months_on_disk(monkeypatch, tmp_path):
    _stub_fetch(monkeypatch)
    _pin(monkeypatch, tmp_path / "cache.json", date(2026, 12, 14))
    bi_rates.CACHE_PATH.write_text(json.dumps({"USD:2026-10": {"2026-10-01": 17966.38}}))
    bi_rates.daily_sell_rates("SGD", 2026, 9)
    text = bi_rates.CACHE_PATH.read_text()
    assert json.loads(text) == {"SGD:2026-09": {"2026-09-01": 14100.0}, "USD:2026-10": {"2026-10-01": 17966.38}}
    assert text == json.dumps(json.loads(text), indent=2, sort_keys=True)


def test_running_month_is_fetched_once_per_day_and_never_on_disk(monkeypatch, tmp_path):
    calls = _stub_fetch(monkeypatch)
    _pin(monkeypatch, tmp_path / "cache.json", date(2026, 12, 14))
    bi_rates.daily_sell_rates("SGD", 2026, 12)
    bi_rates.daily_sell_rates("sgd", 2026, 12)
    assert len(calls) == 1
    monkeypatch.setattr(bi_rates, "_today", lambda: date(2026, 12, 15))
    bi_rates.daily_sell_rates("SGD", 2026, 12)
    assert len(calls) == 2
    assert not bi_rates.CACHE_PATH.exists()


def test_empty_fetch_raises_published_no_rate(monkeypatch, tmp_path):
    calls = _stub_fetch(monkeypatch, rate=None)
    _pin(monkeypatch, tmp_path / "cache.json", date(2026, 12, 14))
    for _ in range(2):
        with pytest.raises(RuntimeError, match=re.escape("Bank Indonesia published no SGD rate for 2026-09.")):
            bi_rates.daily_sell_rates("SGD", 2026, 9)
    assert len(calls) == 2
    assert not bi_rates.CACHE_PATH.exists()


def test_unreadable_cache_counts_as_empty(monkeypatch, tmp_path):
    calls = _stub_fetch(monkeypatch)
    _pin(monkeypatch, tmp_path / "cache.json", date(2026, 12, 14))
    bi_rates.CACHE_PATH.write_text("{not json")
    assert bi_rates.daily_sell_rates("SGD", 2026, 9) == {date(2026, 9, 1): 14100.0}
    assert len(calls) == 1


def test_failed_cache_write_is_ignored(monkeypatch, tmp_path):
    _stub_fetch(monkeypatch)
    _pin(monkeypatch, tmp_path, date(2026, 12, 14))
    assert bi_rates.daily_sell_rates("SGD", 2026, 9) == {date(2026, 9, 1): 14100.0}


def test_memory_cache_is_a_lower_case_module_dict():
    # Story assumption A2: harnesses clear the memory cache by clearing module dicts not named in upper case.
    assert isinstance(bi_rates._memory_cache, dict)
    assert not "_memory_cache".isupper()


class _SignallingLock:
    """Wraps the module's fetch lock and signals each time a thread starts waiting for it."""

    def __init__(self, inner):
        self.inner = inner
        self.waiting = threading.Semaphore(0)

    def __enter__(self):
        self.waiting.release()
        return self.inner.__enter__()

    def __exit__(self, *exc):
        return self.inner.__exit__(*exc)


def _run_concurrently(monkeypatch, tmp_path, keys):
    """Starts one lookup per key; the first blocks inside the fetch until every other lookup waits on the lock."""
    _pin(monkeypatch, tmp_path / "cache.json", date(2026, 12, 14))
    lock = _SignallingLock(bi_rates._fetch_lock)
    monkeypatch.setattr(bi_rates, "_fetch_lock", lock)
    entered, release = threading.Event(), threading.Event()
    calls = []

    def fetch(currency, year, month, headless=False):
        calls.append(currency)
        entered.set()
        assert release.wait(10), "the test never released the first fetch"
        return {date(year, month, 1): 14100.0}

    monkeypatch.setattr(bi_rates, "fetch_daily_sell_rates", fetch)
    results, errors = [], []

    def lookup(code):
        try:
            results.append(bi_rates.daily_sell_rates(code, 2026, 9))
        except Exception as exc:  # noqa: BLE001 - reported by the assertion below
            errors.append(exc)

    first = threading.Thread(target=lookup, args=(keys[0],))
    first.start()
    assert lock.waiting.acquire(timeout=10) and entered.wait(10)
    others = [threading.Thread(target=lookup, args=(k,)) for k in keys[1:]]
    for t in others:
        t.start()
        assert lock.waiting.acquire(timeout=10), "a second lookup never reached the fetch lock"
    release.set()
    for t in [first, *others]:
        t.join(10)
    assert errors == []
    return calls, results


def test_concurrent_lookups_of_one_month_fetch_once(monkeypatch, tmp_path):
    calls, results = _run_concurrently(monkeypatch, tmp_path, ["SGD", "sgd"])
    assert calls == ["SGD"]
    assert results == [{date(2026, 9, 1): 14100.0}] * 2


def test_concurrent_writes_of_two_months_keep_both_keys(monkeypatch, tmp_path):
    calls, _ = _run_concurrently(monkeypatch, tmp_path, ["SGD", "USD"])
    assert calls == ["SGD", "USD"]
    assert json.loads(bi_rates.CACHE_PATH.read_text()) == {
        "SGD:2026-09": {"2026-09-01": 14100.0}, "USD:2026-09": {"2026-09-01": 14100.0}}


def test_cache_write_replaces_the_file_whole_and_leaves_no_temp_file(monkeypatch, tmp_path):
    _stub_fetch(monkeypatch)
    _pin(monkeypatch, tmp_path / "cache.json", date(2026, 12, 14))
    bi_rates.CACHE_PATH.write_text('{"USD:2026-10": {"2026-10-01": 17966.38}}')

    def broken_replace(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(bi_rates.os, "replace", broken_replace)
    assert bi_rates.daily_sell_rates("SGD", 2026, 9) == {date(2026, 9, 1): 14100.0}
    assert bi_rates.CACHE_PATH.read_text() == '{"USD:2026-10": {"2026-10-01": 17966.38}}'
    assert sorted(p.name for p in tmp_path.iterdir()) == ["cache.json"]
