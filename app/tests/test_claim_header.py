"""Part A of RCPJ-3: the claim header, its lists and the Sign-off panel, in a real browser."""
from playwright.sync_api import expect

import lists
from claim_page import chrome, open_page  # noqa: F401

PAYOUT = ["SGD", "IDR", "MYR", "USD", "EUR", "GBP", "AUD", "JPY", "CNY", "HKD", "KRW", "PHP", "THB", "VND", "AED"]


def option_values(page, selector):
    return page.eval_on_selector_all(f"{selector} option", "os => os.map(o => o.value)")


def test_reimburse_in_follows_office_and_overrides_manual_choice(open_page):
    p = open_page().page
    expect(p.locator("h1")).to_have_text("Expense Claim")
    expect(p.locator("#office")).to_have_value("ID")
    expect(p.locator("#payout_currency")).to_have_value("IDR")
    p.select_option("#office", "MY")
    expect(p.locator("#payout_currency")).to_have_value("MYR")
    p.select_option("#office", "SG")
    expect(p.locator("#payout_currency")).to_have_value("SGD")
    p.select_option("#payout_currency", "USD")
    p.select_option("#office", "ID")
    expect(p.locator("#payout_currency")).to_have_value("IDR")


def test_header_row_one_controls(open_page):
    p = open_page().page
    assert option_values(p, "#office") == ["SG", "MY", "ID"]
    assert option_values(p, "#payout_currency") == PAYOUT
    employee = p.locator("#employee_name")
    expect(employee).to_have_attribute("placeholder", "Your full name")
    expect(employee).to_have_attribute("autocomplete", "name")
    expect(employee).to_have_value("")
    expect(p.locator("#downloadBtn")).to_be_disabled()
    expect(p.locator("#downloadLabel")).to_have_text("Download claim")
    for control in ["employee_name", "office", "payout_currency", "client", "project", "project_code",
                    "chargeable", "chargeable_other_entity"]:
        assert p.locator(f'label[for="{control}"]').count() == 1, control


def test_page_requests_the_four_lists(open_page):
    claim = open_page()
    expect(claim.page.locator("#chargeable option")).to_have_count(4)
    for path in ["/api/categories", "/api/chargeable-options", "/api/countries", "/api/lists"]:
        assert claim.count(path) == 1, path


def test_list_failure_shows_error_status(open_page):
    p = open_page(fail={"/api/countries": 500}).page
    expect(p.locator("#status")).to_have_text("Couldn't load the template lists. Is the app server still running?")
    expect(p.locator("#status")).to_have_class("error")


def test_chargeable_has_not_set_then_served_values(open_page):
    p = open_page().page
    expect(p.locator("#chargeable option")).to_have_count(4)
    assert option_values(p, "#chargeable") == [""] + lists.CHARGEABLE_OPTIONS
    expect(p.locator("#chargeable option").first).to_have_text("Not set")


def test_which_entity_shows_only_for_other_entity(open_page):
    p = open_page().page
    expect(p.locator("#chargeable option")).to_have_count(4)
    expect(p.locator("#otherWrap")).to_be_hidden()
    p.select_option("#chargeable", index=2)
    expect(p.locator("#otherWrap")).to_be_visible()
    expect(p.locator("#chargeable_other_entity")).to_have_attribute("placeholder", "Entity name")
    p.select_option("#chargeable", "Yes to client")
    expect(p.locator("#otherWrap")).to_be_hidden()
    p.select_option("#chargeable", index=2)
    p.select_option("#chargeable", "No")
    expect(p.locator("#otherWrap")).to_be_hidden()


def test_client_and_project_suggest_served_names_and_accept_new_ones(open_page):
    p = open_page().page
    served = lists.template_lists()
    expect(p.locator("#clientList option")).to_have_count(len(served["clients"]))
    assert option_values(p, "#clientList") == served["clients"]
    assert option_values(p, "#projectList") == served["projects"]
    expect(p.locator("#client")).to_have_attribute("list", "clientList")
    expect(p.locator("#project")).to_have_attribute("list", "projectList")
    p.fill("#client", "Client Z")
    p.fill("#project", "Project Z")
    expect(p.locator("#client")).to_have_value("Client Z")
    expect(p.locator("#project")).to_have_value("Project Z")
    for control, placeholder in [("client", "Client name"), ("project", "Project name"),
                                 ("project_code", "Project code"), ("chargeable_other_entity", "Entity name")]:
        expect(p.locator(f"#{control}")).to_have_attribute("autocomplete", "off")
        expect(p.locator(f"#{control}")).to_have_attribute("placeholder", placeholder)
    expect(p.locator("#project_code")).to_have_attribute("spellcheck", "false")
    expect(p.locator("fieldset legend")).to_have_text("Same on every receipt")


def test_sign_off_status_follows_approvers(open_page):
    p = open_page().page
    panel = p.locator("details#claimPanel")
    expect(panel).not_to_have_attribute("open", "")
    expect(p.locator("#claimPanel > summary")).to_contain_text("Sign-off")
    expect(p.locator("#claimSummary")).to_have_text("Business Director and Director not set")
    expect(p.locator("#validated_by")).to_have_value(lists.template_lists()["validated_by"])
    p.locator("#claimPanel > summary").click()
    p.locator("#business_director").type("Sam Lee")
    expect(p.locator("#claimSummary")).to_have_text("Director not set")
    p.locator("#director").type("Jo Lim")
    expect(p.locator("#claimSummary")).to_have_text("approvers set")
    assert p.evaluate("claimLogic.signOffText('', 'x')") == "Business Director not set"


def test_header_values_are_not_stored_between_loads(open_page):
    claim = open_page()
    p = claim.page
    p.fill("#employee_name", "Sam Lee")
    p.reload()
    expect(p.locator("#employee_name")).to_have_value("")
    assert p.evaluate("localStorage.length + sessionStorage.length + document.cookie.length") == 0
