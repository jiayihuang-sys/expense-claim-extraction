---
type: memory
topic: decisions
updated: 2026-12-14
sources: [RCPJ-1, RCPJ-2]
---
# Decisions

- Replacing skeleton tests in app/tests/test_vision.py that a ticket supersedes: allowed only for the tests a person approves by name at the plan gate; every other existing test stays. Decided by a person in RCPJ-1.
- Module names for Bank Indonesia rates and conversion: app/bi_rates.py and app/convert.py. Unreviewed: follow it, and flag it again. Assumed in RCPJ-2.
- bi_rates caches: the disk cache path is a module-level str or Path ending in .bi_daily_cache.json; the memory cache is a module-level dict with a lower-case name. Unreviewed: follow it, and flag it again. Assumed in RCPJ-2.
- Clock in bi_rates: read today through a module-level _today function or module-level date names, so tests can freeze it. Unreviewed: follow it, and flag it again. Assumed in RCPJ-2.
- bi_rates lookups: fetch_daily_sell_rates and daily_sell_rates are looked up as module globals at call time, and GET /api/rates calls bi_rates.daily_sell_rates. Unreviewed: follow it, and flag it again. Assumed in RCPJ-2.
- GET /api/rates 502 detail: exact text with a zero-padded month, e.g. "Could not read Bank Indonesia's SGD rate for 2026-09: browser closed". Unreviewed: follow it, and flag it again. Assumed in RCPJ-2.
