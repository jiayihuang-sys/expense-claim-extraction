import pytest
from fastapi.testclient import TestClient

import main
import vision

client = TestClient(main.app, base_url="http://127.0.0.1")
FIELDS = vision.ExtractedReceipt("Kopi Satu", "2026-10-03", 18.5, "MYR", "Coffee at Kopi Satu")


@pytest.fixture
def gemini(monkeypatch):
    calls = []

    def fake(images, timeout=60):
        calls.append(images)
        return FIELDS

    monkeypatch.setattr(vision, "extract_receipt_images", fake)
    return calls


def test_page_loads():
    response = client.get("/")
    assert response.status_code == 200
    assert "Expense Claim" in response.text
    assert 'id="fileInput"' in response.text


def test_health_reports_model_and_key_state(monkeypatch):
    assert client.get("/api/health").json() == {"status": "ok", "model": "gemini-3.5-flash", "gemini_key_set": True}
    monkeypatch.setenv("GEMINI_API_KEY", "")
    assert client.get("/api/health").json()["gemini_key_set"] is False


def test_extract_returns_fields_and_serves_the_stored_image(gemini):
    response = client.post("/api/extract", files={"file": ("lunch.png", b"png-bytes", "image/png")})
    assert response.status_code == 200
    body = response.json()
    assert body["vendor"] == "Kopi Satu"
    assert body["amount"] == 18.5
    assert body["currency"] == "MYR"
    assert body["image_url"] == f"/api/receipts/{body['receipt_id']}/image"
    assert gemini == [[("image/png", b"png-bytes")]]

    image = client.get(body["image_url"])
    assert image.status_code == 200
    assert image.content == b"png-bytes"
    assert image.headers["content-type"] == "image/png"


def test_extract_stores_any_file_under_its_own_suffix(gemini, tmp_path):
    response = client.post("/api/extract", files={"file": ("scan.jpeg", b"jpeg-bytes", "image/jpeg")})
    assert response.status_code == 200
    assert gemini == [[("image/jpeg", b"jpeg-bytes")]]
    assert [p.suffix for p in tmp_path.iterdir()] == [".jpeg"]


def test_extract_defaults_to_jpg_for_a_name_without_suffix(gemini, tmp_path):
    response = client.post("/api/extract", files={"file": ("receipt", b"bytes", "application/octet-stream")})
    assert response.status_code == 200
    assert gemini == [[("image/jpeg", b"bytes")]]
    assert [p.suffix for p in tmp_path.iterdir()] == [".jpg"]


def test_extract_passes_on_the_reason_when_gemini_fails(monkeypatch):
    def fail(images, timeout=60):
        raise vision.ExtractionError("Gemini answered 400: API key not valid.")

    monkeypatch.setattr(vision, "extract_receipt_images", fail)
    response = client.post("/api/extract", files={"file": ("a.jpg", b"x", "image/jpeg")})
    assert response.status_code == 422
    assert response.json()["detail"] == "Gemini answered 400: API key not valid."


@pytest.mark.parametrize("receipt_id", ["nope", "..%2F..%2Fmain.py", "00000000-0000-0000-0000-000000000000"])
def test_unknown_receipt_image_is_404(receipt_id):
    assert client.get(f"/api/receipts/{receipt_id}/image").status_code == 404


def test_other_hosts_are_refused():
    assert TestClient(main.app, base_url="http://evil.example").get("/api/health").status_code == 400
