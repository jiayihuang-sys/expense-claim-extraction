"""The claim template's dropdown lists: the one source every ticket validates against."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import openpyxl

TEMPLATE_PATH = Path(__file__).parent.parent / "template" / "expense-claim-template.xlsx"

# Lists!B2:B30 of the template. The template's "Stationery " has a trailing space; this has none.
CATEGORIES = [
    "Supplies", "Staff Entertainment", "Travel", "Postage", "Receptions",
    "Marketing", "Training", "Telecom", "Software", "Hotel",
    "Printing & Stationery", "Insurance", "Fixed Assets", "Meal",
    "Transportation fee", "Food", "Taxi", "Travel insurance", "E-sim",
    "Flight", "Laptop", "Laptop delivery", "Phone", "Headset",
    "Laptop insurance", "Gift", "Coffee", "Stationery", "Office equipment",
]

# The data validation of Expenses!D12:D65.
COUNTRIES_OF_BOOKING = [
    "United States", "Indonesia", "Malaysia", "Singapore", "Vietnam",
    "Thailand", "Philippines", "India", "Japan", "China", "Hong Kong",
    "Australia", "United Kingdom", "France", "Germany",
]

# The data validation of Expenses!L12:L65.
CHARGEABLE_OPTIONS = ["Yes to client", "Yes to other entity", "No"]

OFFICE_CURRENCY = {"ID": "IDR", "MY": "MYR", "SG": "SGD"}

_DESCRIPTIONS = {
    "Taxi": "Transport", "Transportation fee": "Transport", "Travel": "Transport",
    "Meal": "Meals", "Food": "Meals", "Coffee": "Meals",
}


def description_for(category: str) -> str:
    """The claim description (column C) that belongs to a category (column H)."""
    return _DESCRIPTIONS.get(category, category)


def _column(sheet, column: str) -> list[str]:
    values = (row[0] for row in sheet[f"{column}2:{column}{sheet.max_row}"])
    stripped = (str(cell.value).strip() for cell in values if cell.value is not None)
    return list(dict.fromkeys(v for v in stripped if v))


@lru_cache(maxsize=1)
def template_lists() -> dict:
    """Clients, projects and the validator from the template, read once per process."""
    wb = openpyxl.load_workbook(TEMPLATE_PATH, read_only=True, data_only=True)
    try:
        lists_sheet = wb["Lists"]
        validated_by = wb["Expenses"]["C68"].value
        return {
            "clients": _column(lists_sheet, "D"),
            "projects": _column(lists_sheet, "E"),
            "validated_by": str(validated_by).strip() if validated_by is not None else "",
            "office_currency": dict(OFFICE_CURRENCY),
            "descriptions": {c: description_for(c) for c in CATEGORIES},
        }
    finally:
        wb.close()
