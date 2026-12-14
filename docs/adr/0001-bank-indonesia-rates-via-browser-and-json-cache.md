# 0001 Bank Indonesia rates via a driven browser and a committed JSON cache

## Status
accepted 2026-12-14

## Context
Claim amounts convert to SGD at Bank Indonesia's Kurs Transaksi Sell rate, which an
auditor must be able to look up. Bank Indonesia publishes no API, and its firewall
resets headless and bundled-Chromium connections. Tests run without network.

## Decision
- `app/bi_rates.py` reads the daily Sell series by driving the installed Google Chrome
  with Playwright (`channel="chrome"`, headed). Playwright is a pinned dependency in
  `app/requirements.txt`. It is imported lazily, inside the fetch function only.
- Closed months are cached in `app/.bi_daily_cache.json`, which is committed:
  `{"<CODE>:<YYYY-MM>": {"<YYYY-MM-DD>": rate}}`, indent 2, sorted keys.
  The running month is cached in memory per day and never on disk.
- The claim rate is the highest daily Sell rate of the claim month (`RATE_RULE = "max"`).
  Cross-rates go through IDR. `app/convert.py` holds the conversion rules on top of
  `bi_rates`.

## Consequences
- The app needs Google Chrome on the machine to fetch a new month. CI and containers
  cannot fetch, and they use the committed cache only.
- The committed cache doubles as the test fixture. A new closed month fetched at run
  time changes a tracked file.
- A change to Bank Indonesia's page breaks fetching. The error names the currency and
  month and surfaces as HTTP 502.
- Amounts are binary floats. This deviates from the code standard's money rule and
  should be revisited when the Excel file is written (RCP-5).
