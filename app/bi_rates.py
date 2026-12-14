"""Bank Indonesia Kurs Transaksi Sell rates, per currency and month.

Bank Indonesia publishes no API, so the daily series is read from its page with
Playwright (see docs/adr/0001-bank-indonesia-rates-via-browser-and-json-cache.md).
Rates are IDR per 1 unit of the currency.
"""
from __future__ import annotations

import calendar
import json
import os
import threading
from collections.abc import Callable
from datetime import date, datetime
from pathlib import Path

SUPPORTED_CURRENCIES = {
    "AED", "AUD", "BND", "CAD", "CHF", "CNH", "CNY", "DKK", "EUR", "GBP",
    "HKD", "JPY", "KRW", "KWD", "LAK", "MYR", "NOK", "NZD", "PGK", "PHP",
    "SAR", "SEK", "SGD", "THB", "USD", "VND",
}
ALIASES = {"RM": "MYR"}        # the template's currency dropdown offers RM
QUOTE_UNITS = {"JPY": 100}     # Bank Indonesia quotes JPY per 100 yen

BI_PAGE_URL = "https://www.bi.go.id/en/statistik/informasi-kurs/transaksi-bi/Default.aspx"
_CURRENCY_SELECT = "#ctl00_ctl51_g_77b72e89_2f08_4fc3_9f8f_abc02ffe7737_ctl00_ddlmatauang1"
_SEARCH_BUTTON = "#ctl00_ctl51_g_77b72e89_2f08_4fc3_9f8f_abc02ffe7737_ctl00_btnSearch1"
_PAGE_TIMEOUT_MS = 30_000
_STEP_PAUSE_MS = 300

_SET_RANGE_PERIOD = """() => {
  const el = document.querySelector('#selectPeriod');
  el.value = 'range';
  el.dispatchEvent(new Event('change', {bubbles: true}));
}"""
_SET_DATES = """([from, to]) => {
  document.querySelector('#txtFrom')._flatpickr.setDate(from, true);
  document.querySelector('#txtTo')._flatpickr.setDate(to, true);
}"""
_READ_CHART = """() => {
  const charts = (window.Highcharts && window.Highcharts.charts || []).filter(c => c && c.series && c.series.length);
  if (!charts.length) return null;
  const chart = charts[0];
  const sell = chart.series.find(s => /sell/i.test(s.name));
  if (!sell) return null;
  return {categories: chart.xAxis[0].categories, sell: sell.yData || sell.data.map(p => p.y)};
}"""

# Module state a test can patch: the disk cache of closed months, the memory cache and the clock.
CACHE_PATH: Path = Path(__file__).parent / ".bi_daily_cache.json"
# Lower case on purpose: test harnesses clear module dicts whose names are not upper case (story assumption A2).
_memory_cache: dict[str, dict[date, float]] = {}
_today: Callable[[], date] = date.today
# Serializes disk reads, fetches and disk writes: at most one browser at a time, one writer of CACHE_PATH.
_fetch_lock = threading.Lock()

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


def fetch_daily_sell_rates(currency: str, year: int, month: int, headless: bool = False) -> dict[date, float]:
    """Reads the month's daily Sell series from Bank Indonesia's page in the installed Chrome.

    The site's firewall resets headless and bundled-Chromium connections, hence channel="chrome"
    and a visible window by default.
    """
    from playwright.sync_api import sync_playwright

    code = normalize_currency(currency)
    first = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", headless=headless)
        try:
            page = browser.new_page()
            page.goto(BI_PAGE_URL, wait_until="networkidle", timeout=_PAGE_TIMEOUT_MS)
            page.evaluate(_SET_RANGE_PERIOD)
            page.wait_for_timeout(_STEP_PAUSE_MS)
            page.select_option(_CURRENCY_SELECT, label=code)
            page.wait_for_timeout(_STEP_PAUSE_MS)
            page.evaluate(_SET_DATES, [first.isoformat(), last.isoformat()])
            page.wait_for_timeout(_STEP_PAUSE_MS)
            with page.expect_navigation(wait_until="networkidle", timeout=_PAGE_TIMEOUT_MS):
                page.click(_SEARCH_BUTTON)
            data = page.evaluate(_READ_CHART)
        finally:
            browser.close()
    if not data or not data.get("sell"):
        raise RuntimeError(
            f"Bank Indonesia's page returned no chart for {code} {year:04d}-{month:02d}; "
            "its page structure may have changed since this module was written.")
    return parse_chart_data(data, code)


def _read_disk() -> dict:
    try:
        data = json.loads(Path(CACHE_PATH).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_disk(key: str, rates: dict[date, float]) -> None:
    data = _read_disk()
    data[key] = {d.isoformat(): v for d, v in rates.items()}
    path = Path(CACHE_PATH)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        tmp.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
    except (OSError, ValueError):
        try:
            tmp.unlink()
        except OSError:
            pass


def daily_sell_rates(currency: str, year: int, month: int, headless: bool = False) -> dict[date, float]:
    """Every published day of the month, oldest first, from memory, disk (closed months) or the page."""
    code = normalize_currency(currency)
    period = f"{year:04d}-{month:02d}"
    today = _today()
    closed = (year, month) < (today.year, today.month)
    disk_key = f"{code}:{period}"
    memory_key = f"daily:{disk_key}" if closed else f"daily:{disk_key}@{today.isoformat()}"

    if memory_key in _memory_cache:
        return dict(_memory_cache[memory_key])
    with _fetch_lock:
        return _load_month(code, year, month, closed, disk_key, memory_key, headless)


def _load_month(code: str, year: int, month: int, closed: bool, disk_key: str, memory_key: str,
                headless: bool) -> dict[date, float]:
    """daily_sell_rates under _fetch_lock: memory again, then disk (closed months), then the page."""
    if memory_key in _memory_cache:
        return dict(_memory_cache[memory_key])
    period = f"{year:04d}-{month:02d}"
    rates: dict[date, float] | None = None
    if closed:
        stored = _read_disk().get(disk_key)
        if isinstance(stored, dict) and stored:
            try:
                rates = {date.fromisoformat(d): float(v) for d, v in stored.items()}
            except (TypeError, ValueError):
                rates = None
    fetched = rates is None
    if fetched:
        rates = fetch_daily_sell_rates(code, year, month, headless=headless)
        if not rates:
            raise RuntimeError(f"Bank Indonesia published no {code} rate for {period}.")
    rates = dict(sorted(rates.items()))
    if fetched and closed:
        _write_disk(disk_key, rates)
    _memory_cache[memory_key] = rates
    return dict(rates)


def monthly_sell_rate(currency: str, year: int, month: int) -> float:
    """The claim rate of the month under RATE_RULE, in IDR per 1 unit."""
    return apply_rule(daily_sell_rates(currency, year, month))


def apply_rule(rates: dict[date, float]) -> float:
    values = list(rates.values())
    if RATE_RULE == "avg":
        return sum(values) / len(values)
    return max(values)
