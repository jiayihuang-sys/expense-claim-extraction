"""Receipt field extraction with Gemini.

Calls Gemini through its OpenAI-compatible chat completions endpoint with the
API key from app/.env. Only the receipt image and the prompt are sent.
"""
from __future__ import annotations

import base64
import json
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

import requests
from dotenv import load_dotenv

import lists

load_dotenv(Path(__file__).parent / ".env")

DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_MODEL = "gemini-3.5-flash"

PROMPT = (
    "You read one receipt. Reply with strict JSON only, no markdown fences, with these keys: "
    '{"vendor": string, "date": "YYYY-MM-DD", "amount": number, "currency": "3-letter code", '
    '"category": string, "country_of_booking": string, "remarks": string}. '
    "amount is the total paid. "
    f"category is exactly one value from this list, the single closest one: {lists.CATEGORIES!r}. "
    "Never invent a new category. Always fill category, even when other fields are unreadable. "
    "Restaurant meals and food delivery orders are always the category Meal. "
    "For a hotel stay, date is the check-in date; when the receipt shows no stay dates, "
    "use the payment or booking date. "
    "country_of_booking is the receipt's country: the country of the vendor or venue the receipt "
    "comes from (its address or where it operates), never the payer's country or the country of the "
    f"payment currency. It is one value from this list: {lists.COUNTRIES_OF_BOOKING!r}, "
    "or null when none fits. "
    "Use null for any field the receipt does not show or that is unreadable, except category. "
    "remarks is one short natural phrase under 80 characters that says what the expense was and "
    "names the vendor, for example \"KLIA Ekspres train, KL Sentral to KLIA T1\" or "
    "\"Lunch at O'Briens, KLIA airport\". Leave out the payment method, card details, tax, VAT, "
    "service charges, totals, and receipt, booking or order numbers. "
    "State only what the receipt shows."
)

_REMARK_NOISE = re.compile(
    r"\b(card|visa|master ?card|amex|debit|credit|ending|paid|payment|cash|qris|gopay|ovo|grabpay|"
    r"virtual account|tax|vat|ppn|gst|sst|service (fee|charge)|incl|receipt|ref|reference|"
    r"booking (no|number|code|ref)|order (id|no|number)|invoice|transaction)\b|#|\d{6,}",
    re.IGNORECASE,
)
_REMARK_SPLIT = re.compile(r";|,(?!\d)")  # "Rp50,000" stays whole
_WORD = re.compile(r"[\w']{3,}")
_CATEGORY_LOOKUP = {c.lower(): c for c in lists.CATEGORIES}
_COUNTRY_LOOKUP = {c.lower(): c for c in lists.COUNTRIES_OF_BOOKING}


class ExtractionError(RuntimeError):
    """The receipt could not be read. The message is shown to the user."""


class InvalidCategory(ExtractionError):
    """The model returned a category outside the template's fixed list."""


@dataclass
class ExtractedReceipt:
    vendor: str | None
    date: str | None
    amount: float | None
    currency: str | None
    remarks: str | None
    category: str | None = None
    description: str | None = None
    country_of_booking: str | None = None
    raw_response: str | None = None

    def as_dict(self) -> dict:
        fields = asdict(self)
        del fields["raw_response"]
        return fields


def settings() -> dict:
    """Read at call time so tests and a changed .env take effect."""
    return {
        "api_key": os.environ.get("GEMINI_API_KEY", "").strip(),
        "model": os.environ.get("GEMINI_MODEL", "").strip() or DEFAULT_MODEL,
        "base_url": (os.environ.get("GEMINI_BASE_URL", "").strip() or DEFAULT_BASE_URL).rstrip("/"),
    }


def extract_receipt_images(images: list[tuple[str, bytes]], timeout: int = 60) -> ExtractedReceipt:
    """Sends one receipt as one or more (media_type, bytes) images."""
    cfg = settings()
    if not cfg["api_key"]:
        raise ExtractionError("GEMINI_API_KEY is empty. Put the key in app/.env and restart the app.")
    if not images:
        raise ExtractionError("No receipt image to read.")
    prompt = PROMPT
    if len(images) > 1:
        prompt += f" The {len(images)} images are consecutive pages of this one receipt."
    content = [{"type": "text", "text": prompt}] + [
        {"type": "image_url",
         "image_url": {"url": f"data:{media_type};base64,{base64.b64encode(data).decode()}"}}
        for media_type, data in images
    ]
    payload = {
        "model": cfg["model"],
        "messages": [{"role": "user", "content": content}],
        "response_format": {"type": "json_object"},
    }
    try:
        response = requests.post(
            f"{cfg['base_url']}/chat/completions",
            headers={"Authorization": f"Bearer {cfg['api_key']}", "Content-Type": "application/json"},
            json=payload,
            timeout=timeout,
        )
    except requests.ConnectionError as exc:
        raise ExtractionError(
            f"Can't reach Gemini at {cfg['base_url']}. Check the network connection and press Retry.") from exc
    except requests.RequestException as exc:
        raise ExtractionError(_unreadable(str(exc), cfg["api_key"])) from exc
    if response.status_code != 200:
        raise ExtractionError(_unreadable(
            f"Gemini answered {response.status_code}: {_error_text(response)}", cfg["api_key"]))
    try:
        text = response.json()["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as exc:
        raise ExtractionError("Gemini sent an answer without content.") from exc
    return parse_extraction_response(text)


def _unreadable(error: str, api_key: str) -> str:
    return f"Gemini could not read the receipt: {error.replace(api_key, '***')}"


def _error_text(response: requests.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    if isinstance(body, list) and body:
        body = body[0]
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict):
        return str(error.get("message", ""))[:200]
    return str(body)[:200]


def parse_extraction_response(content: str) -> ExtractedReceipt:
    """Pure parsing step: unit-tested without a network call.

    A reply that is JSON but no object, or has no category key, raises TypeError or
    KeyError on purpose: the request then ends with status 500.
    """
    text = (content or "").strip()
    if text.startswith("```"):
        text = text.strip("`").strip()
        if text.lower().startswith("json"):
            text = text[4:].strip()
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise ExtractionError(f"Model response was not valid JSON: {content!r}") from exc

    category = _match_category(data["category"])
    vendor = _text(data.get("vendor"))
    remarks = data.get("remarks")
    remarks = _clean_remarks(remarks) if isinstance(remarks, str) else ""
    country = data.get("country_of_booking")
    return ExtractedReceipt(
        vendor=vendor,
        date=data.get("date"),
        amount=data.get("amount"),
        currency=data.get("currency"),
        remarks=_apply_vendor_rule(vendor, remarks),
        category=category,
        description=lists.description_for(category),
        country_of_booking=_COUNTRY_LOOKUP.get(country.strip().lower()) if isinstance(country, str) else None,
        raw_response=content,
    )


def _match_category(value) -> str:
    category = _CATEGORY_LOOKUP.get(value.strip().lower()) if isinstance(value, str) else None
    if category is None:
        raise InvalidCategory(
            f"Model returned category '{value}', which is not one of the template's fixed values: "
            f"{lists.CATEGORIES}")
    return category


def _clean_remarks(text: str) -> str:
    """Drops payment, tax and reference parts; keeps the text when every part is noise."""
    parts = [p.strip() for p in _REMARK_SPLIT.split(text) if p.strip()]
    kept = [p for p in parts if not _REMARK_NOISE.search(p)]
    return ", ".join(kept) if kept else text.strip()


def _apply_vendor_rule(vendor: str | None, remarks: str) -> str | None:
    """Names the vendor in the remarks when they do not already."""
    if not vendor:
        return remarks or None
    if not remarks:
        return vendor
    vendor_norm = vendor.lower().replace("\u2019", "'")
    word = _WORD.search(vendor_norm)
    first_word = word.group(0) if word else vendor_norm[:8]
    if first_word in remarks.lower().replace("\u2019", "'"):
        return remarks
    return f"{vendor}: {remarks}"


def _text(value) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None
