"""Drives the real claim page in headless Google Chrome, with every request served by the app in-process.

Requests to http://127.0.0.1:8000 go to TestClient(main.app). Any other host is aborted and recorded,
so no test reaches the network. The model is stubbed and October 2026 rates come from the committed
app/.bi_daily_cache.json.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

import bi_rates
import main
import vision

APP_URL = "http://127.0.0.1:8000"
SAMPLES = Path(__file__).resolve().parents[2] / "samples"
SAMPLE_FILES = [SAMPLES / "receipt-01-cafe-myr.png", SAMPLES / "receipt-02-taxi-idr.png",
                SAMPLES / "receipt-03-software-usd.png"]
SHOP = vision.ExtractedReceipt("Shop", "2026-10-05", 12.5, "MYR", "Lunch at Shop", category="Meal",
                               description="Meals", country_of_booking="Malaysia")
NO_DETAIL = 599  # a `fail` value that answers 500 with a body that carries no detail
_DROPPED_HEADERS = {"content-length", "content-encoding", "transfer-encoding", "connection"}


@dataclass
class ClaimPage:
    page: object
    requests: list[str] = field(default_factory=list)
    held: list[object] = field(default_factory=list)
    foreign: list[str] = field(default_factory=list)
    hold: set[str] = field(default_factory=set)  # paths left unanswered; a test may add one mid-way

    def count(self, path_with_query: str) -> int:
        return self.requests.count(path_with_query)


_session: dict = {}  # one Playwright and one Chrome per test session, shared by every module that imports `chrome`


def _launch():
    if "browser" not in _session:
        from playwright.sync_api import sync_playwright

        manager = sync_playwright().start()
        try:
            _session["browser"] = manager.chromium.launch(channel="chrome", headless=True)
        except Exception:
            manager.stop()
            raise
        _session["manager"] = manager
    return _session["browser"]


@pytest.fixture(scope="session")
def chrome():
    try:
        browser = _launch()
    except Exception as exc:  # pragma: no cover - depends on the machine
        pytest.skip(f"Google Chrome for Playwright is not available: {exc}")
    yield browser
    if "browser" in _session:
        _session.pop("browser").close()
        _session.pop("manager").stop()


@pytest.fixture
def open_page(monkeypatch, chrome):
    opened: list[tuple[object, ClaimPage]] = []

    def factory(*, fail: dict[str, int] | None = None, hold: set[str] | None = None, model=SHOP) -> ClaimPage:
        fail = fail or {}
        hold = hold or set()
        monkeypatch.setattr(bi_rates, "_today", lambda: date(2026, 12, 14))
        monkeypatch.setattr(vision, "extract_receipt_images", lambda images, timeout=60: model)
        client = TestClient(main.app, base_url="http://127.0.0.1")
        context = chrome.new_context(viewport={"width": 1280, "height": 800})
        page = context.new_page()
        page.set_default_timeout(5000)
        claim = ClaimPage(page, hold=set(hold))

        def handle(route):
            request = route.request
            url = urlsplit(request.url)
            if f"{url.scheme}://{url.netloc}" != APP_URL:
                claim.foreign.append(request.url)
                route.abort()
                return
            target = url.path + (f"?{url.query}" if url.query else "")
            claim.requests.append(target)
            if url.path in claim.hold:
                claim.held.append(route)
                return
            if url.path in fail:
                status = fail[url.path]
                if status == NO_DETAIL:
                    route.fulfill(status=500, json={})
                else:
                    route.fulfill(status=status, json={"detail": "stub failure"})
                return
            headers = {k: v for k, v in request.headers.items() if k.lower() not in {"host", "content-length"}}
            response = client.request(request.method, target, content=request.post_data_buffer, headers=headers)
            out_headers = {k: v for k, v in response.headers.items() if k.lower() not in _DROPPED_HEADERS}
            route.fulfill(status=response.status_code, headers=out_headers, body=response.content)

        page.route("**/*", handle)
        page.goto(APP_URL + "/")
        opened.append((context, claim))
        return claim

    yield factory
    for context, claim in opened:
        context.close()
        assert claim.foreign == []


def wait_until(page, condition, timeout_s: float = 5.0) -> None:
    """Wait for a test-side condition without sleeping: each evaluate lets Playwright dispatch route events."""
    deadline = time.monotonic() + timeout_s
    while not condition():
        assert time.monotonic() < deadline, "condition not met in time"
        page.evaluate("0")


def png_payloads(count: int) -> list[dict]:
    """In-memory files for Playwright's set_input_files; the stub model never reads their bytes."""
    data = SAMPLE_FILES[0].read_bytes()
    return [{"name": f"receipt-{i:02d}.png", "mimeType": "image/png", "buffer": data} for i in range(1, count + 1)]
