---
type: memory
topic: testing-rules
updated: 2026-12-14
sources: [RCPJ-2]
---
# Testing rules

- Name mutable module caches in lower case, such as _memory_cache: the held-out QA harness clears only module dicts whose names are not all upper case. Learned in RCPJ-2.
- Never add a test that only asserts a name or string literal; record the intent in a code comment next to the code instead. Learned in RCPJ-2.
