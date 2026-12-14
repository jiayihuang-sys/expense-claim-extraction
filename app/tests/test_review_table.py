"""Part B of RCPJ-3: the receipt review table, driven in a real browser."""
import hashlib
import re

from playwright.sync_api import expect

from claim_page import NO_DETAIL, SAMPLE_FILES, chrome, open_page, png_payloads, wait_until  # noqa: F401
from test_pdf import blank_pdf

ROWS = "#rows tr.receipt"


def add_files(claim, count=3):
    claim.page.set_input_files("#fileInput", [str(f) for f in SAMPLE_FILES[:count]])
    expect(claim.page.locator(ROWS)).to_have_count(count)
    return claim.page


def numbers(page):
    return page.locator(f"{ROWS} td.no").all_text_contents()


def sgd_cells(page):
    return page.locator(f"{ROWS} td.sgd")


# Step 5: adding and reading receipts

def test_three_receipts_join_as_numbered_rows(open_page):
    claim = open_page()
    p = claim.page
    expect(p.locator("#empty")).to_be_visible()
    expect(p.locator("#empty h2")).to_have_text("Nothing on the claim yet")
    expect(p.locator("#sheet")).to_be_hidden()
    add_files(claim)
    assert numbers(p) == ["01", "02", "03"]
    for i in range(3):
        row = p.locator(ROWS).nth(i)
        expect(row.locator("input[type=date]")).to_have_value("2026-10-05")
        expect(row.locator("select.country")).to_have_value("Malaysia")
        expect(row.locator("select.category")).to_have_value("Meal")
        expect(row.locator("input.currency")).to_have_value("MYR")
        expect(row.locator("input.amount")).to_have_value("12.50")
    expect(p.locator("#empty")).to_be_hidden()
    expect(p.locator("#sheet")).to_be_visible()
    expect(p.locator("#sheet h2")).to_have_text("Receipts")
    for label in ["Date, No. 3", "Country of booking, No. 3", "Category, No. 3", "Currency, No. 3", "Amount, No. 3",
                  "Photo and remarks, No. 1, Shop", "Checked, No. 1, Shop", "Remove No. 1, Shop"]:
        expect(p.get_by_label(label, exact=True)).to_have_count(1)
    expect(p.locator("#status")).to_have_text(
        "All 3 receipts read. Check them against their photos, then accept 3 unflagged.")
    expect(p.locator("#queue")).to_be_hidden()


def test_file_input_takes_many_images_and_pdfs(open_page):
    p = open_page().page
    picker = p.locator("#drop #fileInput")
    expect(picker).to_have_attribute("accept", "image/*,.pdf")
    expect(picker).to_have_attribute("multiple", "")
    expect(p.locator("#drop")).to_contain_text("Add receipts")
    expect(p.locator("#drop")).to_contain_text("Choose files")


def test_each_row_keeps_the_sha256_of_its_file(open_page):
    claim = open_page()
    p = add_files(claim, 1)
    expect(p.locator(f"{ROWS} td.sgd")).to_have_text("3.94")
    assert p.evaluate("state.rows[0].sha256") == hashlib.sha256(SAMPLE_FILES[0].read_bytes()).hexdigest()


def test_more_than_54_files_leaves_the_rest_out(open_page):
    claim = open_page(hold={"/api/extract"})
    p = claim.page
    p.set_input_files("#fileInput", png_payloads(60))
    expect(p.locator("#queue li")).to_have_count(54)
    expect(p.locator("#status")).to_have_text("The claim template holds 54 receipts; 6 files left out.")
    expect(p.locator("#status")).to_have_class("error")
    wait_until(p, lambda: len(claim.held) >= 2)
    expect(p.locator("#queue li .pill", has_text="reading…")).to_have_count(2)
    expect(p.locator("#queue li .pill", has_text="waiting")).to_have_count(52)
    assert len(claim.held) == 2


def test_undo_cannot_push_the_claim_past_54_receipts(open_page):
    claim = open_page()
    p = claim.page
    p.set_input_files("#fileInput", png_payloads(53))
    expect(p.locator(ROWS)).to_have_count(53)
    claim.hold.add("/api/extract")
    p.set_input_files("#fileInput", png_payloads(2))
    expect(p.locator("#status")).to_have_text("The claim template holds 54 receipts; 1 file left out.")
    p.get_by_role("button", name="Remove No. 1, Shop").click()
    expect(p.locator("#status").get_by_role("button", name="Undo")).to_be_visible()
    p.set_input_files("#fileInput", png_payloads(1))
    expect(p.locator("#queue li")).to_have_count(2)
    undo = p.locator("#status").get_by_role("button", name="Undo")
    if undo.count():
        undo.click()
    assert p.evaluate("state.rows.length + state.queue.length") <= 54
    expect(p.locator("#status").get_by_role("button", name="Undo")).to_have_count(0)


def test_capacity_counts_rows_already_in_the_table(open_page):
    claim = open_page()
    p = claim.page
    p.set_input_files("#fileInput", png_payloads(54))
    expect(p.locator(ROWS)).to_have_count(54)
    p.set_input_files("#fileInput", png_payloads(1))
    expect(p.locator("#status")).to_have_text("The claim template holds 54 receipts; 1 file left out.")
    expect(p.locator("#queue")).to_be_hidden()
    expect(p.locator(ROWS)).to_have_count(54)


def test_failed_read_without_detail_offers_retry_and_remove(open_page):
    claim = open_page(fail={"/api/extract": NO_DETAIL})
    p = claim.page
    p.set_input_files("#fileInput", str(SAMPLE_FILES[0]))
    entry = p.locator("#queue li")
    expect(entry).to_contain_text("couldn't read")
    expect(entry).to_have_attribute("title", "The server could not read this receipt.")
    expect(p.locator("#status")).to_have_text(
        "1 receipt couldn't be read: The server could not read this receipt.")
    expect(p.locator("#status")).to_have_class("error")
    expect(p.locator("#downloadLabel")).to_have_text("1 unread: retry or remove")
    expect(p.get_by_role("button", name="Retry receipt-01-cafe-myr.png")).to_be_visible()
    p.get_by_role("button", name="Remove receipt-01-cafe-myr.png").click()
    expect(p.locator("#queue li")).to_have_count(0)
    expect(p.locator("#queue")).to_be_hidden()
    expect(p.locator("#downloadLabel")).to_have_text("Download claim")


def test_failed_read_shows_the_server_detail_and_retry_reads_again(open_page):
    claim = open_page(fail={"/api/extract": 422})
    p = claim.page
    p.set_input_files("#fileInput", str(SAMPLE_FILES[0]))
    expect(p.locator("#queue li")).to_have_attribute("title", "stub failure")
    p.get_by_role("button", name="Retry receipt-01-cafe-myr.png").click()
    expect(p.locator("#queue li")).to_contain_text("couldn't read")
    assert claim.count("/api/extract") == 2


def test_read_fails_with_the_list_message_when_the_lists_did_not_load(open_page):
    claim = open_page(fail={"/api/countries": 500})
    p = claim.page
    lists_failed = "Couldn't load the template lists. Is the app server still running?"
    expect(p.locator("#status")).to_have_text(lists_failed)
    p.set_input_files("#fileInput", str(SAMPLE_FILES[0]))
    entry = p.locator("#queue li")
    expect(entry).to_contain_text("couldn't read")
    expect(entry).to_have_attribute("title", lists_failed)
    expect(p.locator("#status")).to_have_text("1 receipt couldn't be read: " + lists_failed)
    expect(p.locator("#status")).to_have_class("error")
    expect(p.locator("#downloadLabel")).to_have_text("1 unread: retry or remove")


def test_reading_status_and_download_label_while_reading(open_page):
    claim = open_page(hold={"/api/extract"})
    p = claim.page
    p.set_input_files("#fileInput", [str(f) for f in SAMPLE_FILES[:2]])
    expect(p.locator("#status")).to_contain_text(
        "Reading 2 receipts… about 8 seconds each, 2 at a time. Each one joins the table once read.")
    expect(p.locator("#status progress")).to_have_count(1)
    expect(p.locator("#queue li .pill").first).to_have_text("reading…")
    expect(p.locator("#downloadLabel")).to_have_text("Reading receipts…")
    expect(p.locator("#downloadBtn")).to_be_disabled()


def test_third_file_waits_while_two_are_read(open_page):
    claim = open_page(hold={"/api/extract"})
    p = claim.page
    p.set_input_files("#fileInput", [str(f) for f in SAMPLE_FILES[:3]])
    expect(p.locator("#queue li .pill")).to_have_text(["reading…", "reading…", "waiting"])


def test_pdf_the_server_did_not_render_previews_as_a_document(open_page):
    claim = open_page()
    p = claim.page
    p.set_input_files("#fileInput", {"name": "bill.pdf", "mimeType": "application/pdf", "buffer": b"not a pdf"})
    expect(p.locator(ROWS)).to_have_count(1)
    expect(p.locator(f"{ROWS} .thumb .doc")).to_have_count(1)
    p.get_by_label("Photo and remarks, No. 1, Shop").click()
    expect(p.locator('tr.detail object[type="application/pdf"]')).to_have_attribute("aria-label", "Receipt Shop")


def test_rendered_pdf_previews_the_stored_png(open_page):
    claim = open_page()
    p = claim.page
    p.set_input_files("#fileInput", {"name": "bill.pdf", "mimeType": "application/pdf", "buffer": blank_pdf(1)})
    expect(p.locator(ROWS)).to_have_count(1)
    expect(p.locator(f"{ROWS} .thumb img")).to_have_attribute("src", re.compile(r"^/api/receipts/[0-9a-f-]+/image$"))


# Step 6: claim month, rates and the "In SGD" cell

def test_rows_convert_at_claim_month_rates(open_page):
    claim = open_page()
    p = add_files(claim)
    expect(sgd_cells(p)).to_have_text(["3.94", "3.94", "3.94"])
    expect(p.locator("#sheetMeta")).to_have_text(
        "3 receipts dated Oct 2026. Claim month Oct 2026, from most of the receipts: "
        "the form's Month and the Bank Indonesia rates for every amount.")


def test_one_rate_request_per_currency_and_month(open_page):
    claim = open_page()
    p = add_files(claim)
    expect(sgd_cells(p)).to_have_text(["3.94", "3.94", "3.94"])
    assert claim.count("/api/rates?currency=MYR&year=2026&month=10") == 1
    assert claim.count("/api/rates?currency=SGD&year=2026&month=10") == 1
    assert not [r for r in claim.requests if "currency=IDR" in r]


def test_rate_failure_shows_no_rate(open_page):
    claim = open_page(fail={"/api/rates": 502})
    p = add_files(claim, 1)
    expect(sgd_cells(p)).to_have_text("no rate")
    expect(p.get_by_label("Checked, No. 1, Shop")).to_be_disabled()
    expect(p.locator("#downloadBtn")).to_be_disabled()
    expect(p.locator("#acceptAllBtn")).to_be_hidden()


def test_pending_rate_shows_rate_ellipsis(open_page):
    claim = open_page(hold={"/api/rates"})
    p = add_files(claim, 1)
    expect(sgd_cells(p)).to_have_text("rate…")


# Step 7: editing in place and the detail row

def test_amount_currency_and_date_edits_reconvert(open_page):
    claim = open_page()
    p = add_files(claim, 1)
    amount = p.get_by_label("Amount, No. 1")
    amount.fill("1.250,00")
    expect(sgd_cells(p)).to_have_text("393.52")
    amount.blur()
    expect(amount).to_have_value("1,250.00")
    amount.fill("12,5")
    expect(sgd_cells(p)).to_have_text("3.94")
    currency = p.get_by_label("Currency, No. 1")
    currency.fill("idr")
    expect(currency).to_have_value("IDR")
    amount.fill("44,000")
    expect(sgd_cells(p)).to_have_text("3.09")
    p.get_by_label("Date, No. 1").fill("")
    expect(sgd_cells(p)).to_have_text("–")
    expect(p.locator("#sheetMeta")).to_have_text("1 receipt.")


def test_rm_is_stored_as_myr(open_page):
    claim = open_page()
    p = add_files(claim, 1)
    p.get_by_label("Currency, No. 1").fill("rm")
    expect(sgd_cells(p)).to_have_text("3.94")
    assert p.evaluate("state.rows[0].currency") == "MYR"


def test_invalid_currency_shows_dash_without_request(open_page):
    claim = open_page()
    p = add_files(claim, 1)
    p.get_by_label("Currency, No. 1").fill("US")
    expect(sgd_cells(p)).to_have_text("–")
    expect(p.get_by_label("Checked, No. 1, Shop")).to_be_disabled()
    assert not [r for r in claim.requests if "currency=US&" in r]


def test_category_change_updates_default_description_only(open_page):
    claim = open_page()
    p = add_files(claim, 1)
    photo = p.get_by_label("Photo and remarks, No. 1, Shop")
    expect(photo).to_have_attribute("aria-expanded", "false")
    photo.click()
    expect(photo).to_have_attribute("aria-expanded", "true")
    description = p.get_by_label("Claim description")
    expect(description).to_have_value("Meals")
    p.get_by_label("Category, No. 1").select_option("Taxi")
    expect(description).to_have_value("Transport")
    description.fill("Team dinner")
    p.get_by_label("Category, No. 1").select_option("Meal")
    expect(description).to_have_value("Team dinner")


def test_category_select_offers_every_category(open_page):
    claim = open_page()
    p = add_files(claim, 1)
    options = p.get_by_label("Category, No. 1").locator("option")
    expect(options).to_have_count(30)
    expect(options.first).to_have_text("Pick a category")
    countries = p.get_by_label("Country of booking, No. 1").locator("option")
    expect(countries).to_have_count(16)
    expect(countries.first).to_have_text("Not set")


def test_detail_row_shows_picture_and_close_returns_focus(open_page):
    claim = open_page()
    p = add_files(claim, 1)
    photo = p.get_by_label("Photo and remarks, No. 1, Shop")
    photo.click()
    detail = p.locator("tr.detail")
    expect(detail.locator("td")).to_have_attribute("colspan", "9")
    expect(detail.locator("img")).to_have_attribute("alt", "Receipt photo: Shop")
    link = detail.get_by_role("link", name="Open full size")
    expect(link).to_have_attribute("target", "_blank")
    remarks = detail.get_by_label("Remarks")
    expect(remarks).to_have_attribute("rows", "3")
    expect(remarks).to_have_value("Lunch at Shop")
    expect(detail).to_contain_text("File: receipt-01-cafe-myr.png")
    detail.get_by_role("button", name="Close").click()
    expect(photo).to_have_attribute("aria-expanded", "false")
    expect(photo).to_be_focused()
    expect(p.locator("tr.detail")).to_be_hidden()


def test_several_detail_rows_can_be_open(open_page):
    claim = open_page()
    p = add_files(claim, 2)
    p.get_by_label("Photo and remarks, No. 1, Shop").click()
    p.get_by_label("Photo and remarks, No. 2, Shop").click()
    expect(p.locator("tr.detail:visible")).to_have_count(2)


# Step 8: groups, checking, Accept unflagged, Download state

def test_accept_unflagged_checks_rows_and_enables_download(open_page):
    claim = open_page()
    p = add_files(claim)
    accept = p.locator("#acceptAllBtn")
    expect(accept).to_have_text("Accept 3 unflagged")
    expect(p.locator("#downloadBtn")).to_be_disabled()
    expect(p.locator("#downloadLabel")).to_have_text("3 to check")
    accept.click()
    expect(accept).to_be_hidden()
    assert p.locator("tr.group.clean .hint").text_content() == "3 of 3 checked"
    expect(p.locator("#downloadBtn")).to_be_enabled()
    expect(p.locator("#downloadLabel")).to_have_text("Download · 3 receipts")
    expect(p.locator("#status")).to_have_text("Accepted 3 receipts. Every receipt is checked; download when ready.")
    expect(p.locator("#downloadBtn")).to_be_focused()


def test_unflagged_group_header_hides_while_only_one_group_has_rows(open_page):
    claim = open_page()
    p = add_files(claim, 1)
    expect(p.locator("tr.group.flagged")).to_be_hidden()
    expect(p.locator("tr.group.clean")).to_be_hidden()
    expect(p.locator("tr.group.clean th")).to_have_attribute("scope", "colgroup")


def test_accept_focuses_the_heading_while_a_row_is_unchecked(open_page):
    claim = open_page()
    p = add_files(claim, 2)
    expect(sgd_cells(p)).to_have_text(["3.94", "3.94"])
    p.get_by_label("Currency, No. 2").fill("US")
    p.locator("#acceptAllBtn").click()
    expect(p.locator("#status")).to_have_text("Accepted 1 receipt. 1 still needs a look at the top of the table.")
    expect(p.locator("#sheet h2")).to_be_focused()
    expect(p.locator("#downloadLabel")).to_have_text("1 to check")


def test_checkbox_disabled_until_converted(open_page):
    claim = open_page(hold={"/api/rates"})
    p = add_files(claim, 1)
    expect(p.get_by_label("Checked, No. 1, Shop")).to_be_disabled()


def test_editing_a_checked_row_keeps_it_checked(open_page):
    claim = open_page()
    p = add_files(claim, 1)
    box = p.get_by_label("Checked, No. 1, Shop")
    box.check()
    expect(p.locator("#downloadLabel")).to_have_text("Download · 1 receipt")
    p.get_by_label("Amount, No. 1").fill("20")
    p.get_by_label("Category, No. 1").select_option("Taxi")
    expect(box).to_be_checked()
    assert p.evaluate("state.rows[0].touched") is True


# Step 9: remove and undo

def test_remove_renumbers_and_undo_restores(open_page):
    claim = open_page()
    p = add_files(claim)
    p.get_by_label("Photo and remarks, No. 2, Shop").click()
    removed_file = p.locator("tr.detail:visible").text_content()
    p.get_by_role("button", name="Remove No. 2, Shop").click()
    assert numbers(p) == ["01", "02"]
    expect(p.locator("#status")).to_contain_text("Removed No. 2, Shop. Later receipts moved up.")
    expect(p.locator("#status").get_by_role("button", name="Undo")).to_be_visible()
    expect(p.get_by_role("button", name="Remove No. 2, Shop")).to_be_focused()
    p.locator("#status").get_by_role("button", name="Undo").click()
    assert numbers(p) == ["01", "02", "03"]
    expect(p.locator("#status")).to_have_text("Restored No. 2, Shop.")
    expect(p.get_by_role("button", name="Remove No. 2, Shop")).to_be_focused()
    assert p.locator("tr.detail:visible").text_content() == removed_file


def test_removing_last_row_focuses_previous_then_file_input(open_page):
    claim = open_page()
    p = add_files(claim, 2)
    p.get_by_role("button", name="Remove No. 2, Shop").click()
    expect(p.locator("#status")).to_contain_text("Removed No. 2, Shop.")
    expect(p.locator("#status")).not_to_contain_text("Later receipts moved up.")
    expect(p.get_by_role("button", name="Remove No. 1, Shop")).to_be_focused()
    p.get_by_role("button", name="Remove No. 1, Shop").click()
    expect(p.locator("#fileInput")).to_be_focused()
    expect(p.locator("#empty")).to_be_visible()


def test_only_the_last_removal_can_be_undone(open_page):
    claim = open_page()
    p = add_files(claim)
    first_id = p.evaluate("state.rows[0].id")
    third_id = p.evaluate("state.rows[2].id")
    p.get_by_role("button", name="Remove No. 1, Shop").click()
    p.get_by_role("button", name="Remove No. 2, Shop").click()
    p.locator("#status").get_by_role("button", name="Undo").click()
    assert p.evaluate("state.rows.map(r => r.id)")[-1] == third_id
    assert first_id not in p.evaluate("state.rows.map(r => r.id)")
    expect(p.locator("#status").get_by_role("button", name="Undo")).to_have_count(0)
