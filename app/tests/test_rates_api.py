from fastapi.testclient import TestClient

import bi_rates
import main

client = TestClient(main.app, base_url="http://127.0.0.1")


def _refuse_lookup(*args, **kwargs):
    raise AssertionError("daily_sell_rates was called")


def test_rates_returns_highest_sgd_sell_rate_of_the_month():
    r = client.get("/api/rates", params={"currency": "sgd", "year": 2026, "month": 9})
    assert r.status_code == 200
    assert r.json() == {"currency": "SGD", "year": 2026, "month": 9, "sell_rate_idr": 14143.4, "days": 22,
                        "basis": "Bank Indonesia Kurs Transaksi, Sell, highest daily rate in the claim month",
                        "rule": "max"}


def test_rates_accepts_the_rm_alias():
    r = client.get("/api/rates", params={"currency": "RM", "year": 2026, "month": 10})
    assert r.status_code == 200
    assert r.json()["currency"] == "MYR" and r.json()["sell_rate_idr"] == 4488.46


def test_rates_for_idr_is_one_without_lookup(monkeypatch):
    monkeypatch.setattr(bi_rates, "daily_sell_rates", _refuse_lookup)
    r = client.get("/api/rates", params={"currency": "idr", "year": 2026, "month": 9})
    assert r.status_code == 200
    assert r.json() == {"currency": "IDR", "year": 2026, "month": 9, "sell_rate_idr": 1.0, "days": None,
                        "basis": bi_rates.RATE_RULE_TEXT["max"], "rule": "max"}


def test_rates_for_inr_is_422_with_manual_rate_text():
    r = client.get("/api/rates", params={"currency": "INR", "year": 2026, "month": 9})
    assert r.status_code == 422
    assert r.json()["detail"] == "Bank Indonesia Kurs Transaksi does not quote 'INR'; enter its rate manually."


def test_rates_page_failure_is_502(monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("browser closed")

    monkeypatch.setattr(bi_rates, "daily_sell_rates", broken)
    r = client.get("/api/rates", params={"currency": "sgd", "year": 2026, "month": 9})
    assert r.status_code == 502
    assert r.json()["detail"] == "Could not read Bank Indonesia's sgd rate for 2026-09: browser closed"


def test_rates_month_out_of_range_is_422(monkeypatch):
    monkeypatch.setattr(bi_rates, "daily_sell_rates", _refuse_lookup)
    for month in (0, 13):
        r = client.get("/api/rates", params={"currency": "SGD", "year": 2026, "month": month})
        assert r.status_code == 422


def test_rates_year_before_2000_is_422_without_lookup(monkeypatch):
    monkeypatch.setattr(bi_rates, "daily_sell_rates", _refuse_lookup)
    r = client.get("/api/rates", params={"currency": "SGD", "year": 1900, "month": 9})
    assert r.status_code == 422


def test_rates_year_after_next_year_is_422_without_lookup(monkeypatch):
    from datetime import date

    monkeypatch.setattr(bi_rates, "daily_sell_rates", _refuse_lookup)
    monkeypatch.setattr(bi_rates, "_today", lambda: date(2026, 12, 14))
    r = client.get("/api/rates", params={"currency": "SGD", "year": 2028, "month": 1})
    assert r.status_code == 422
    assert r.json()["detail"] == "year must be between 2000 and 2027."


def test_rates_accepts_next_year(monkeypatch):
    from datetime import date

    monkeypatch.setattr(bi_rates, "_today", lambda: date(2026, 12, 14))
    monkeypatch.setattr(bi_rates, "daily_sell_rates", lambda code, year, month: {date(year, month, 1): 14100.0})
    r = client.get("/api/rates", params={"currency": "SGD", "year": 2027, "month": 1})
    assert r.status_code == 200 and r.json()["sell_rate_idr"] == 14100.0
