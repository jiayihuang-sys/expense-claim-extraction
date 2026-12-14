import json

import pytest
import requests

import lists
import vision


class FakeResponse:
    def __init__(self, status_code=200, body=None, text=""):
        self.status_code = status_code
        self._body = body
        self.text = text

    def json(self):
        if self._body is None:
            raise ValueError("no json")
        return self._body


def answer(content):
    return FakeResponse(body={"choices": [{"message": {"content": content}}]})


GOOD = ('{"vendor": "Kopi Satu", "date": "2026-10-03", "amount": 18.5, "currency": "myr", '
        '"category": "Coffee", "country_of_booking": "Malaysia", "remarks": "Coffee at Kopi Satu"}')


def test_parse_reads_the_five_fields():
    result = vision.parse_extraction_response(GOOD)
    assert result.as_dict() == {
        "vendor": "Kopi Satu", "date": "2026-10-03", "amount": 18.5, "currency": "myr",
        "remarks": "Coffee at Kopi Satu", "category": "Coffee", "description": "Meals",
        "country_of_booking": "Malaysia",
    }


def test_parse_accepts_a_fenced_answer():
    assert vision.parse_extraction_response(f"```json\n{GOOD}\n```").vendor == "Kopi Satu"


def test_parse_passes_date_amount_currency_through():
    result = vision.parse_extraction_response(
        '{"vendor": " ", "date": "3 Oct 2026", "amount": "1,250.00", "currency": "myr", '
        '"category": "Hotel", "remarks": null}')
    assert (result.date, result.amount, result.currency) == ("3 Oct 2026", "1,250.00", "myr")
    assert result.vendor is None


@pytest.mark.parametrize("content", ["not json", ""])
def test_parse_refuses_an_answer_that_is_no_json_object(content):
    with pytest.raises(vision.ExtractionError):
        vision.parse_extraction_response(content)


def test_request_goes_to_gemini_with_key_model_and_image(monkeypatch):
    seen = {}

    def fake_post(url, headers, json, timeout):
        seen.update(url=url, headers=headers, json=json)
        return answer(GOOD)

    monkeypatch.setattr(vision.requests, "post", fake_post)
    result = vision.extract_receipt_images([("image/png", b"png-bytes")])

    assert result.amount == 18.5
    assert seen["url"] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert seen["headers"]["Authorization"] == "Bearer test-key"
    assert seen["json"]["model"] == "gemini-3.5-flash"
    parts = seen["json"]["messages"][0]["content"]
    assert parts[0]["type"] == "text"
    assert parts[1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_model_and_endpoint_come_from_the_environment(monkeypatch):
    seen = {}
    monkeypatch.setenv("GEMINI_MODEL", "other-model")
    monkeypatch.setenv("GEMINI_BASE_URL", "http://127.0.0.1:9999/v1/")
    monkeypatch.setattr(vision.requests, "post",
                        lambda url, headers, json, timeout: seen.update(url=url, model=json["model"]) or answer(GOOD))
    vision.extract_receipt_images([("image/png", b"x")])
    assert seen == {"url": "http://127.0.0.1:9999/v1/chat/completions", "model": "other-model"}


def test_missing_key_is_reported_before_any_call(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    with pytest.raises(vision.ExtractionError, match="GEMINI_API_KEY"):
        vision.extract_receipt_images([("image/png", b"x")])


def test_gemini_error_status_carries_its_message(monkeypatch):
    monkeypatch.setattr(vision.requests, "post", lambda *a, **k: FakeResponse(
        status_code=400, body=[{"error": {"message": "API key not valid."}}]))
    with pytest.raises(vision.ExtractionError, match="400: API key not valid"):
        vision.extract_receipt_images([("image/png", b"x")])


def test_connection_failure_hides_the_key(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("Bearer test-key refused")

    monkeypatch.setattr(vision.requests, "post", boom)
    with pytest.raises(vision.ExtractionError) as info:
        vision.extract_receipt_images([("image/png", b"x")])
    assert "test-key" not in str(info.value)


def parse(**fields):
    return vision.parse_extraction_response(json.dumps(fields))


def test_parse_ac6_transport_remarks_get_vendor_prefix():
    result = vision.parse_extraction_response(
        '{"vendor": "KLIA Ekspres", "date": "2026-10-22", "amount": 55, "currency": "MYR", '
        '"category": "Transportation fee", '
        '"remarks": "Airport train, KL Sentral to Terminal 1; paid by card 5540"}')
    assert result.category == "Transportation fee"
    assert result.description == "Transport"
    assert result.remarks == "KLIA Ekspres: Airport train, KL Sentral to Terminal 1"


@pytest.mark.parametrize("vendor, category, remarks, expected, description", [
    ("Traveloka", "Flight",
     "Traveloka: flights JKT-SIN 5 Oct and SIN-JKT 9 Oct, Rp50,000 service fee incl. PPN, "
     "paid Bank Virtual Account, receipt #1234567890123456789",
     "Traveloka: flights JKT-SIN 5 Oct and SIN-JKT 9 Oct", "Flight"),
    ("Massuro T3I 02", "Meal", "Nasi goreng at Massuro, Soekarno-Hatta Terminal 3",
     "Nasi goreng at Massuro, Soekarno-Hatta Terminal 3", "Meals"),
    ("Fore Coffee", "Coffee", "Iced latte at Fore Coffee; paid BCA", "Iced latte at Fore Coffee", "Meals"),
    ("O'Briens", "Meal", "Lunch at O'Briens, KLIA airport", "Lunch at O'Briens, KLIA airport", "Meals"),
])
def test_parse_remarks_cases(vendor, category, remarks, expected, description):
    result = parse(vendor=vendor, category=category, remarks=remarks)
    assert result.remarks == expected
    assert result.description == description


def test_parse_category_is_matched_case_insensitively():
    result = parse(vendor=None, date=None, amount=None, currency=None, category="coffee",
                   country_of_booking=None, remarks=None)
    assert result.category == "Coffee"
    assert [result.vendor, result.date, result.amount, result.currency, result.country_of_booking,
            result.remarks] == [None] * 6


@pytest.mark.parametrize("category", ["Snacks", None, 7])
def test_parse_refuses_a_category_outside_the_list(category):
    with pytest.raises(vision.InvalidCategory) as info:
        parse(category=category)
    assert f"'{category}'" in str(info.value)
    assert "not one of the template's fixed values" in str(info.value)


def test_invalid_category_is_an_extraction_error():
    assert issubclass(vision.InvalidCategory, vision.ExtractionError)


def test_parse_refuses_text_that_is_not_json():
    with pytest.raises(vision.ExtractionError) as info:
        vision.parse_extraction_response("not json at all")
    assert str(info.value) == "Model response was not valid JSON: 'not json at all'"


def test_parse_accepts_a_fenced_json_reply():
    assert vision.parse_extraction_response('```json\n{"category": "Hotel"}\n```').category == "Hotel"


@pytest.mark.parametrize("country, expected", [("malaysia", "Malaysia"), ("Brazil", None), (None, None)])
def test_parse_matches_the_country_of_booking(country, expected):
    assert parse(category="Hotel", country_of_booking=country).country_of_booking == expected


def test_parse_remarks_fall_back_to_the_vendor():
    assert parse(vendor="Grab", category="Taxi", remarks=None).remarks == "Grab"
    assert parse(vendor=None, category="Taxi", remarks=None).remarks is None
    assert parse(vendor="O\u2019Briens", category="Meal", remarks="Lunch at O'Briens").remarks == "Lunch at O'Briens"


def test_parse_keeps_remarks_without_vendor():
    assert parse(category="Taxi", remarks="Ride to the airport; paid cash").remarks == "Ride to the airport"


def test_parse_keeps_noisy_remarks_when_every_part_is_noise():
    assert parse(category="Taxi", remarks="Paid by card").remarks == "Paid by card"


def test_parse_keeps_the_raw_response_out_of_the_dict():
    content = '{"category": "Hotel"}'
    result = vision.parse_extraction_response(content)
    assert result.raw_response == content
    assert "raw_response" not in result.as_dict()


@pytest.mark.parametrize("content, error", [("[1, 2]", TypeError), ('{"vendor": "x"}', KeyError)])
def test_parse_lets_a_non_object_answer_escape(content, error):
    with pytest.raises(error):
        vision.parse_extraction_response(content)


def test_prompt_names_every_category_and_country():
    assert all(c in vision.PROMPT for c in lists.CATEGORIES + lists.COUNTRIES_OF_BOOKING)
    assert repr(lists.CATEGORIES) in vision.PROMPT
    assert repr(lists.COUNTRIES_OF_BOOKING) in vision.PROMPT
    for rule in ("check-in", "Meal", "null", "80 characters", "country_of_booking", "category"):
        assert rule in vision.PROMPT


def _capture(monkeypatch):
    seen = {}

    def fake_post(url, headers, json, timeout):
        seen.update(json=json, timeout=timeout)
        return answer(GOOD)

    monkeypatch.setattr(vision.requests, "post", fake_post)
    return seen


def test_several_images_add_the_consecutive_pages_suffix(monkeypatch):
    seen = _capture(monkeypatch)
    vision.extract_receipt_images([("image/png", b"one"), ("image/png", b"two")])
    parts = seen["json"]["messages"][0]["content"]
    assert len(parts) == 3
    assert parts[0]["text"] == vision.PROMPT + " The 2 images are consecutive pages of this one receipt."


def test_one_image_sends_the_prompt_alone(monkeypatch):
    seen = _capture(monkeypatch)
    vision.extract_receipt_images([("image/png", b"one")])
    assert seen["json"]["messages"][0]["content"][0]["text"] == vision.PROMPT
    assert seen["json"]["response_format"] == {"type": "json_object"}
    assert seen["timeout"] == 60


def test_no_image_is_refused(monkeypatch):
    _capture(monkeypatch)
    with pytest.raises(vision.ExtractionError, match="No receipt image to read."):
        vision.extract_receipt_images([])


def test_connection_error_asks_to_check_the_network(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.ConnectionError("Bearer test-key refused")

    monkeypatch.setattr(vision.requests, "post", boom)
    with pytest.raises(vision.ExtractionError) as info:
        vision.extract_receipt_images([("image/png", b"x")])
    assert str(info.value) == ("Can't reach Gemini at https://generativelanguage.googleapis.com/v1beta/openai. "
                               "Check the network connection and press Retry.")


def test_other_request_failure_hides_the_key(monkeypatch):
    def boom(*args, **kwargs):
        raise requests.Timeout("Bearer test-key")

    monkeypatch.setattr(vision.requests, "post", boom)
    with pytest.raises(vision.ExtractionError) as info:
        vision.extract_receipt_images([("image/png", b"x")])
    assert str(info.value).startswith("Gemini could not read the receipt: ")
    assert "test-key" not in str(info.value)


def test_error_status_is_reported_as_unreadable(monkeypatch):
    monkeypatch.setattr(vision.requests, "post", lambda *a, **k: FakeResponse(
        status_code=400, body=[{"error": {"message": "API key not valid."}}]))
    with pytest.raises(vision.ExtractionError) as info:
        vision.extract_receipt_images([("image/png", b"x")])
    assert str(info.value) == "Gemini could not read the receipt: Gemini answered 400: API key not valid."
