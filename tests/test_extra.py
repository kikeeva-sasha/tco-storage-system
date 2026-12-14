"""Дополнительные проверки сбоя кэша, статики, авторизации и контрольных сумм."""

import pytest
from app.core import cache
from app.config import ROOT


def test_outage(login, monkeypatch):
    class Broken:
        async def set(self, *args, **kwargs):
            raise ConnectionError

    monkeypatch.setattr(cache, "client", Broken())
    monkeypatch.setattr(cache, "retry_at", 0)
    c = login()
    assert cache.retry_at > 0
    assert c.post("/scenarios/3/calculate").json()["recommendation"]["crossings"] == [
        26
    ]


@pytest.mark.parametrize(
    "route",
    [
        "/",
        "/static/app.js",
        "/plotly.js",
        "/docs",
        "/openapi.json",
        "/swagger/swagger-ui-bundle.js",
    ],
)
def test_assets(client, route):
    assert client.get(route).status_code == 200


def test_policy(login):
    c = login("admin")
    assert c.put("/settings", json={"retention": {"Документы": 365}}).status_code == 200
    assert c.get("/inventory?uid=2").json()["uid"] == 2
    assert c.get("/inventory?uid=1000").status_code == 404
    assert c.get("/inventory/9999/download").status_code == 404
    assert c.put("/settings", json={"retention": {"Документы": 0}}).status_code == 422


def test_overflow(login):
    c = login()
    assert (
        c.post(
            "/scenarios",
            json=dict(
                data_volume_gb=1,
                name="Максимум",
                storage_period_months=600,
                growth_rate=1,
            ),
        ).status_code
        == 422
    )
    assert (
        c.post(
            "/scenarios/3/options",
            json=dict(storage_type="local", cloud_price_per_gb_month=2),
        ).status_code
        == 422
    )


def test_files(login):
    c = login()
    root = ROOT / "inbox" / "3"
    (root / "new.txt").write_bytes(b"new test")
    assert c.post("/inventory/scan").json()["added"] == 1
    assert c.get("/inventory").json()["stats"]["count"] == 5
    assert c.get("/scenarios?user_id=2").json() == []
    assert (
        c.get("/scenarios/3/results").json()["recommendation"]["savings"] == "158520.82"
    )


def test_automatic_archive(login):
    c = login("admin")
    old = c.get("/settings").json()
    try:
        assert (
            c.put("/settings", json={"retention": {"Документы": 5}}).status_code == 200
        )
        files = c.get("/inventory?uid=2").json()["items"]
        assert any(f["archived"] and f["expired"] for f in files)
        assert any(not f["archived"] for f in files)
        assert any(e["action"] == "Автоархив" for e in c.get("/audit-log").json())
    finally:
        c.put("/settings", json=old)
