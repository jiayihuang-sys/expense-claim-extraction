"""Expense claim extraction: the skeleton.

Upload one receipt image, Gemini reads it, the page lists the fields.
The tickets in docs/tickets/ add the rest of the claim flow.
"""
from __future__ import annotations

import mimetypes
import os
import re
import uuid
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, HTMLResponse

import lists
import pdf_pages
import vision
import bi_rates

APP_DIR = Path(__file__).parent
UPLOADS_DIR = APP_DIR / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)

_RECEIPT_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

app = FastAPI(title="Expense claim extraction")
# Requests whose Host is another machine are refused, which stops DNS-rebinding pages
# from driving the app.
ALLOWED_HOSTS = [h.strip() for h in os.environ.get("RECEIPT_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")
                 if h.strip()]
app.add_middleware(TrustedHostMiddleware, allowed_hosts=ALLOWED_HOSTS)


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (APP_DIR / "static" / "index.html").read_text(encoding="utf-8")


@app.get("/api/health")
def health() -> dict:
    cfg = vision.settings()
    return {"status": "ok", "model": cfg["model"], "gemini_key_set": bool(cfg["api_key"])}


@app.get("/api/categories")
def categories() -> list[str]:
    return lists.CATEGORIES


@app.get("/api/countries")
def countries() -> list[str]:
    return lists.COUNTRIES_OF_BOOKING


@app.get("/api/chargeable-options")
def chargeable_options() -> list[str]:
    return lists.CHARGEABLE_OPTIONS


@app.get("/api/lists")
def template_lists() -> dict:
    return lists.template_lists()


@app.post("/api/extract")
async def extract(file: UploadFile = File(...)) -> dict:
    if not vision.settings()["api_key"]:
        raise HTTPException(status_code=500, detail="GEMINI_API_KEY is not set. Add it to app/.env.")
    receipt_id = str(uuid.uuid4())
    data = await file.read()
    pdf_pages_read = None
    if pdf_pages.is_pdf(data):
        try:
            pages = pdf_pages.render_pages(data)
        except pdf_pages.PdfError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        stored = pdf_pages.png_bytes(pdf_pages.stack(pages))
        (UPLOADS_DIR / f"{receipt_id}.png").write_bytes(stored)
        pdf_pages_read = len(pages)
        if len(pages) == 1:
            images = [("image/png", stored)]
        else:
            images = [("image/png", pdf_pages.png_bytes(page)) for page in pages]
    else:
        suffix = Path(file.filename or "receipt.jpg").suffix or ".jpg"
        (UPLOADS_DIR / f"{receipt_id}{suffix}").write_bytes(data)
        images = [(mimetypes.guess_type(f"receipt{suffix}")[0] or "image/jpeg", data)]
    try:
        extracted = vision.extract_receipt_images(images)
    except vision.ExtractionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    return {"receipt_id": receipt_id, "image_url": f"/api/receipts/{receipt_id}/image", **extracted.as_dict(),
            "rendered_from_pdf": pdf_pages_read is not None, "pdf_pages_read": pdf_pages_read}


@app.get("/api/receipts/{receipt_id}/image")
def receipt_image(receipt_id: str) -> FileResponse:
    """The stored receipt image. An id that is no UUID finds nothing."""
    if _RECEIPT_ID.match(receipt_id):
        matches = sorted(UPLOADS_DIR.glob(f"{receipt_id}.*"))
        if matches:
            return FileResponse(matches[0])
    raise HTTPException(status_code=404, detail="No stored image for this receipt; upload it again.")


RATES_FIRST_YEAR = 2000


@app.get("/api/rates")
def rates(currency: str, year: int = Query(ge=RATES_FIRST_YEAR), month: int = Query(ge=1, le=12)) -> dict:
    """The claim month's Bank Indonesia Sell rate for one currency, in IDR per 1 unit.

    The year is bounded before any lookup, so a request cannot send the browser after
    arbitrary months. The upper bound is next year, read through bi_rates' clock.
    """
    last_year = bi_rates._today().year + 1
    if year > last_year:
        raise HTTPException(status_code=422, detail=f"year must be between {RATES_FIRST_YEAR} and {last_year}.")
    def body(code: str, sell_rate_idr: float, days: int | None) -> dict:
        return {"currency": code, "year": year, "month": month, "sell_rate_idr": sell_rate_idr, "days": days,
                "basis": bi_rates.RATE_RULE_TEXT[bi_rates.RATE_RULE], "rule": bi_rates.RATE_RULE}

    if currency.strip().upper() == "IDR":
        return body("IDR", 1.0, None)
    try:
        code = bi_rates.normalize_currency(currency)
        daily = bi_rates.daily_sell_rates(code, year, month)
        rate = bi_rates.apply_rule(daily)
    except bi_rates.UnsupportedCurrency as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"Could not read Bank Indonesia's {currency} rate for {year:04d}-{month:02d}: {exc}") from exc
    return body(code, rate, len(daily))
