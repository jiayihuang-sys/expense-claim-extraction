from pathlib import Path

import pytest
from fastapi.testclient import TestClient

import main
import vision

client = TestClient(main.app, base_url="http://127.0.0.1")
SAMPLES = Path(__file__).resolve().parent.parent.parent / "samples"
FIELDS = vision.ExtractedReceipt("Kopi Satu", "2026-10-03", 18.5, "MYR", "Coffee at Kopi Satu",
                                 category="Coffee", description="Meals", country_of_booking="Malaysia",
                                 raw_response="{}")


class Gemini:
    """Stands in for vision.extract_receipt_images and records each call."""

    def __init__(self):
        self.calls = []
        self.reply = lambda images: FIELDS

    def __call__(self, images, timeout=60):
        self.calls.append(images)
        return self.reply(images)


@pytest.fixture
def gemini(monkeypatch):
    fake = Gemini()
    monkeypatch.setattr(vision, "extract_receipt_images", fake)
    return fake


def _post_sample(name="receipt-01-cafe-myr.png", media_type="image/png"):
    return client.post("/api/extract", files={"file": (name, (SAMPLES / name).read_bytes(), media_type)})


def test_extract_returns_category_description_and_country(gemini):
    response = _post_sample()
    assert response.status_code == 200
    body = response.json()
    assert body["category"] == "Coffee"
    assert body["description"] == "Meals"
    assert body["country_of_booking"] == "Malaysia"
    assert "raw_response" not in body


def test_extract_refuses_a_category_outside_the_list(gemini):
    gemini.reply = lambda images: vision.parse_extraction_response('{"category": "Snacks"}')
    response = _post_sample()
    assert response.status_code == 422
    assert "'Snacks'" in response.json()["detail"]


def test_extract_without_key_stops_before_storing(gemini, monkeypatch, tmp_path):
    monkeypatch.setenv("GEMINI_API_KEY", "")
    response = _post_sample()
    assert response.status_code == 500
    assert response.json()["detail"] == "GEMINI_API_KEY is not set. Add it to app/.env."
    assert gemini.calls == []
    assert list(tmp_path.iterdir()) == []


def test_extract_lets_a_non_object_answer_end_in_500(gemini):
    gemini.reply = lambda images: vision.parse_extraction_response("[1, 2]")
    quiet = TestClient(main.app, base_url="http://127.0.0.1", raise_server_exceptions=False)
    response = quiet.post("/api/extract", files={"file": ("a.png", b"png-bytes", "image/png")})
    assert response.status_code == 500
