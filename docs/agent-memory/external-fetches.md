---
type: memory
topic: external-fetches
updated: 2026-12-14
sources: [RCPJ-2]
---
# External fetches

- Bound every query parameter that can trigger a browser or network fetch (year, month, currency) and return 422 before any lookup runs. Learned in RCPJ-2.
- Serialize browser fetches behind one module lock and recheck the cache inside it, so concurrent requests launch at most one Chrome. Learned in RCPJ-2.
- Write shared cache files under that lock to a temp file in the same folder, then os.replace it, and remove the temp file on failure. Learned in RCPJ-2.
