from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import main
import vision
from test_pdf import blank_pdf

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


def test_extract_reads_a_two_page_pdf_as_two_pngs(gemini, tmp_path):
    response = client.post("/api/extract", files={"file": ("ticket.jpg", blank_pdf(2), "image/jpeg")})
    assert response.status_code == 200
    body = response.json()
    assert body["rendered_from_pdf"] is True
    assert body["pdf_pages_read"] == 2
    assert len(gemini.calls) == 1
    assert [media_type for media_type, _ in gemini.calls[0]] == ["image/png", "image/png"]
    rid = body["receipt_id"]
    assert [p.name for p in tmp_path.iterdir()] == [f"{rid}.png"]
    assert Image.open(tmp_path / f"{rid}.png").size == (400, 1200)
    image = client.get(body["image_url"])
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"


def test_extract_one_page_pdf_sends_the_stored_png(gemini, tmp_path):
    response = client.post("/api/extract", files={"file": ("invoice.pdf", blank_pdf(1), "application/pdf")})
    assert response.status_code == 200
    body = response.json()
    assert body["pdf_pages_read"] == 1
    assert gemini.calls == [[("image/png", (tmp_path / f"{body['receipt_id']}.png").read_bytes())]]


def test_extract_reads_only_the_first_three_pages(gemini):
    response = client.post("/api/extract", files={"file": ("long.pdf", blank_pdf(5), "application/pdf")})
    assert response.json()["pdf_pages_read"] == 3
    assert len(gemini.calls[0]) == 3


def test_extract_refuses_a_broken_pdf_without_calling_gemini(gemini, tmp_path):
    response = client.post("/api/extract", files={"file": ("x.pdf", b"%PDF-1.4 broken", "application/pdf")})
    assert response.status_code == 422
    assert "upload that" in response.json()["detail"]
    assert gemini.calls == []
    assert list(tmp_path.iterdir()) == []


def test_extract_jpeg_is_sent_as_is(gemini, tmp_path):
    data = (SAMPLES / "receipt-05-taxi-idr.jpg").read_bytes()
    response = client.post("/api/extract", files={"file": ("receipt-05-taxi-idr.jpg", data, "image/jpeg")})
    assert response.status_code == 200
    body = response.json()
    assert body["rendered_from_pdf"] is False
    assert body["pdf_pages_read"] is None
    assert gemini.calls == [[("image/jpeg", data)]]
    assert [p.suffix for p in tmp_path.iterdir()] == [".jpg"]
