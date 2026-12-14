"""Bank Indonesia Kurs Transaksi Sell rates, per currency and month.

Bank Indonesia publishes no API, so the daily series is read from its page with
Playwright (see docs/adr/0001-bank-indonesia-rates-via-browser-and-json-cache.md).
Rates are IDR per 1 unit of the currency.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime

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


def apply_rule(rates: dict[date, float]) -> float:
    values = list(rates.values())
    if RATE_RULE == "avg":
        return sum(values) / len(values)
    return max(values)
