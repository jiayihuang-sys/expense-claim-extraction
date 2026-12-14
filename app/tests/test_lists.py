import hashlib

import openpyxl

import lists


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
