"""Test vectors for the pure rules of the claim screen (window.claimLogic), run in the real page."""
import pytest

from claim_page import chrome, open_page  # noqa: F401

RATES = """new Map([['MYR|2026-10', {status: 'ok', rate: 4488.46}], ['SGD|2026-10', {status: 'ok', rate: 14257.56}]])"""


@pytest.fixture
def page(open_page):
    return open_page().page


def run(page, expression, arg=None):
    return page.evaluate(f"arg => {expression}", arg)


@pytest.mark.parametrize("typed,parsed", [
    ("1.234,56", 1234.56), ("1,234.56", 1234.56), ("12,5", 12.5), ("12,50", 12.5), ("44,000", 44000),
    (" 1 250 ", 1250), ("", None), ("1.250,00", 1250), ("12.5", 12.5), ("abc", None),
])
def test_parse_amount_follows_the_separator_table(page, typed, parsed):
    assert run(page, "claimLogic.parseAmount(arg)", typed) == parsed


@pytest.mark.parametrize("amount,currency,shown", [
    (12.5, "MYR", "12.50"), (44000, "IDR", "44,000"), (1250, "MYR", "1,250.00"), (1500, "JPY", "1,500"),
])
def test_format_amount_uses_whole_numbers_only_for_whole_currencies(page, amount, currency, shown):
    assert run(page, "claimLogic.formatAmount(arg[0], arg[1])", [amount, currency]) == shown
    assert run(page, "claimLogic.parseAmount(arg)", shown) == amount


def test_normalize_currency_upper_cases_and_maps_rm(page):
    assert run(page, "claimLogic.normalizeCurrency(arg)", " rm ") == "MYR"
    assert run(page, "claimLogic.normalizeCurrency(arg)", "usd") == "USD"


@pytest.mark.parametrize("dates,month", [
    (["2026-09-30", "2026-09-12", "2026-10-02"], "2026-09"),
    (["2026-09-30", "2026-10-02"], "2026-10"),
    (["", None, "2026-1"], ""),
    ([f"2026-09-{d % 30 + 1:02d}" for d in range(48)] + ["2026-10-01"] * 6, "2026-09"),
])
def test_claim_month_matches_the_server_rule(page, dates, month):
    assert run(page, "claimLogic.claimMonth(arg)", dates) == month


@pytest.mark.parametrize("dates,span", [
    (["2026-09-01", "2026-10-05"], "Sep and Oct 2026"),
    (["2026-08-01", "2026-09-01", "2026-10-01", "2026-09-03"], "Aug, Sep and Oct 2026"),
    (["2025-12-30", "2026-01-02"], "Dec 2025 and Jan 2026"),
    (["2026-10-05"], "Oct 2026"),
])
def test_month_span_names_each_month_once(page, dates, span):
    assert run(page, "claimLogic.monthSpan(arg)", dates) == span


def test_sheet_meta_text_names_the_claim_month(page):
    assert run(page, "claimLogic.sheetMetaText(arg)", ["2026-10-05"] * 3) == (
        "3 receipts dated Oct 2026. Claim month Oct 2026, from most of the receipts: "
        "the form's Month and the Bank Indonesia rates for every amount.")
    assert run(page, "claimLogic.sheetMetaText(arg)", [None]) == "1 receipt."


def test_sgd_text_has_two_decimals_and_separators(page):
    assert run(page, "claimLogic.sgdText(arg)", 1234.5) == "1,234.50"


def test_sha256_hex_of_bytes(page):
    assert page.evaluate("claimLogic.sha256Hex(new TextEncoder().encode('abc'))") == (
        "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")


@pytest.mark.parametrize("row,month,rates,expected", [
    ({"currency": "SGD", "amount": 12.5}, "2026-10", "new Map()", {"state": "ok", "text": "12.50"}),
    ({"currency": "MYR", "amount": 12.5}, "2026-10", RATES, {"state": "ok", "text": "3.94"}),
    ({"currency": "IDR", "amount": 44000}, "2026-10", RATES, {"state": "ok", "text": "3.09"}),
    ({"currency": "MYR", "amount": 12.5}, "2026-10", "new Map([['SGD|2026-10', {status: 'ok', rate: 1}], "
                                                     "['MYR|2026-10', {status: 'loading'}]])",
     {"state": "pending", "text": "rate…"}),
    ({"currency": "MYR", "amount": 12.5}, "2026-10", "new Map([['SGD|2026-10', {status: 'error'}], "
                                                     "['MYR|2026-10', {status: 'ok', rate: 1}]])",
     {"state": "error", "text": "no rate"}),
    ({"currency": "US", "amount": 12.5}, "2026-10", RATES, {"state": "incomplete", "text": "–"}),
    ({"currency": "MYR", "amount": None}, "2026-10", RATES, {"state": "incomplete", "text": "–"}),
    ({"currency": "MYR", "amount": 12.5}, "", RATES, {"state": "incomplete", "text": "–"}),
])
def test_sgd_cell_states(page, row, month, rates, expected):
    cell = page.evaluate(f"([row, month]) => claimLogic.sgdCell(row, month, {rates})", [row, month])
    assert {"state": cell["state"], "text": cell["text"]} == expected


def test_rates_needed_skip_idr_and_bad_codes(page):
    assert run(page, "claimLogic.ratesNeeded(arg)", {"currency": "MYR", "amount": 1}) == ["MYR", "SGD"]
    assert run(page, "claimLogic.ratesNeeded(arg)", {"currency": "SGD", "amount": 1}) == []
    assert run(page, "claimLogic.ratesNeeded(arg)", {"currency": "IDR", "amount": 1}) == ["SGD"]
    assert run(page, "claimLogic.ratesNeeded(arg)", {"currency": "US", "amount": 1}) == []


def test_row_flags_are_empty_until_the_flag_rules_arrive(page):
    assert run(page, "claimLogic.rowFlags(arg)", {"currency": "MYR", "amount": 1}) == []


@pytest.mark.parametrize("rows,queue,expected", [
    ([], [], {"disabled": True, "label": "Download claim"}),
    ([{"done": False}], [{"state": "waiting"}], {"disabled": True, "label": "Reading receipts…"}),
    ([{"done": True}], [{"state": "failed"}], {"disabled": True, "label": "1 unread: retry or remove"}),
    ([{"done": False}, {"done": False}], [], {"disabled": True, "label": "2 to check"}),
    ([{"done": True}], [], {"disabled": False, "label": "Download · 1 receipt"}),
    ([{"done": True}] * 3, [], {"disabled": False, "label": "Download · 3 receipts"}),
])
def test_download_state_first_match_wins(page, rows, queue, expected):
    assert run(page, "claimLogic.downloadState(arg[0], arg[1])", [rows, queue]) == expected


@pytest.mark.parametrize("counts,text", [
    ({"read": 3, "flagged": 0, "ready": 3}, "All 3 receipts read. Check them against their photos, then accept 3 unflagged."),
    ({"read": 1, "flagged": 1, "ready": 0}, "All 1 receipt read. 1 needs a look at the top of the table."),
    ({"read": 4, "flagged": 2, "ready": 2},
     "All 4 receipts read. 2 need a look at the top of the table. Check the rest against their photos, then accept 2 unflagged."),
])
def test_read_done_text(page, counts, text):
    assert run(page, "claimLogic.readDoneText(arg.read, arg.flagged, arg.ready)", counts) == text


@pytest.mark.parametrize("accepted,unchecked,text", [
    (3, 0, "Accepted 3 receipts. Every receipt is checked; download when ready."),
    (1, 1, "Accepted 1 receipt. 1 still needs a look at the top of the table."),
    (2, 2, "Accepted 2 receipts. 2 still need a look at the top of the table."),
])
def test_accepted_text(page, accepted, unchecked, text):
    assert run(page, "claimLogic.acceptedText(arg[0], arg[1])", [accepted, unchecked]) == text
