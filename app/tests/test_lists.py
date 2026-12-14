import hashlib

import openpyxl
from fastapi.testclient import TestClient

import lists
import main

client = TestClient(main.app, base_url="http://127.0.0.1")


def _template_cells(*refs):
    wb = openpyxl.load_workbook(lists.TEMPLATE_PATH, read_only=True, data_only=True)
    try:
        return [wb[sheet][cell].value for sheet, cell in refs]
    finally:
        wb.close()


def test_description_follows_the_category():
    categories = ("Taxi", "Transportation fee", "Travel", "Meal", "Food", "Coffee", "Hotel", "Software")
    assert [lists.description_for(c) for c in categories] == \
        ["Transport", "Transport", "Transport", "Meals", "Meals", "Meals", "Hotel", "Software"]


def test_categories_mirror_the_template_lists_sheet():
    wb = openpyxl.load_workbook(lists.TEMPLATE_PATH, read_only=True, data_only=True)
    try:
        values = [row[0] for row in wb["Lists"].iter_rows(min_row=2, max_row=30, min_col=2, max_col=2,
                                                          values_only=True)]
    finally:
        wb.close()
    assert [v.strip() for v in values] == lists.CATEGORIES
    assert len(lists.CATEGORIES) == 29
    assert all(c == c.strip() for c in lists.CATEGORIES)


def _validation_list(validations, cell):
    for dv in validations:
        if cell in dv.sqref:
            return dv.formula1.strip('"').split(",")
    raise AssertionError(f"no validation covers {cell}")


def test_countries_and_chargeable_options_equal_the_template_validations():
    wb = openpyxl.load_workbook(lists.TEMPLATE_PATH)
    try:
        validations = wb["Expenses"].data_validations.dataValidation
        assert _validation_list(validations, "D12") == lists.COUNTRIES_OF_BOOKING
        assert _validation_list(validations, "L12") == lists.CHARGEABLE_OPTIONS
    finally:
        wb.close()


def test_template_lists_reads_clients_projects_and_validator():
    d2, e2 = _template_cells(("Lists", "D2"), ("Lists", "E2"))
    result = lists.template_lists()
    assert d2.strip() in result["clients"]
    assert e2.strip() in result["projects"]
    assert len(set(result["clients"])) == len(result["clients"])
    assert len(set(result["projects"])) == len(result["projects"])
    assert result["validated_by"] == ""
    assert result["office_currency"] == {"ID": "IDR", "MY": "MYR", "SG": "SGD"}
    assert result["descriptions"] == {c: lists.description_for(c) for c in lists.CATEGORIES}


def test_reading_the_lists_leaves_the_template_unchanged():
    before = hashlib.sha256(lists.TEMPLATE_PATH.read_bytes()).hexdigest()
    lists.template_lists.cache_clear()
    lists.template_lists()
    assert hashlib.sha256(lists.TEMPLATE_PATH.read_bytes()).hexdigest() == before


def test_categories_endpoint_returns_the_29_categories():
    response = client.get("/api/categories")
    assert response.status_code == 200
    body = response.json()
    assert body == lists.CATEGORIES
    assert len(body) == 29
    assert body[0] == "Supplies"
    assert body[13] == "Meal"
    assert body[27] == "Stationery" and len(body[27]) == 10
    assert body[28] == "Office equipment"


def test_countries_and_chargeable_endpoints_keep_the_order():
    countries = client.get("/api/countries")
    assert countries.status_code == 200
    assert countries.json() == [
        "United States", "Indonesia", "Malaysia", "Singapore", "Vietnam",
        "Thailand", "Philippines", "India", "Japan", "China", "Hong Kong",
        "Australia", "United Kingdom", "France", "Germany",
    ]
    options = client.get("/api/chargeable-options")
    assert options.status_code == 200
    assert options.json() == ["Yes to client", "Yes to other entity", "No"]


def test_lists_endpoint_serves_currency_descriptions_clients_projects():
    response = client.get("/api/lists")
    assert response.status_code == 200
    body = response.json()
    assert body["office_currency"] == {"ID": "IDR", "MY": "MYR", "SG": "SGD"}
    assert list(body["descriptions"]) == client.get("/api/categories").json()
    assert body["descriptions"]["Taxi"] == "Transport"
    assert body["descriptions"]["Coffee"] == "Meals"
    assert body["descriptions"]["Hotel"] == "Hotel"
    assert body["descriptions"]["Software"] == "Software"
    d2, e2 = _template_cells(("Lists", "D2"), ("Lists", "E2"))
    assert d2.strip() in body["clients"]
    assert e2.strip() in body["projects"]
    assert len(set(body["clients"])) == len(body["clients"])
    assert len(set(body["projects"])) == len(body["projects"])
