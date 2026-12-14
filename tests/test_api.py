"""Интеграционные проверки ролей, расчётов, каталога и каскадов."""

import sqlite3
import pytest
from app.config import ROOT

sample = dict(name="Проверка", storage_period_months=4, data_volume_gb=1)


@pytest.mark.parametrize(
    "path",
    [
        "/scenarios",
        "/audit-log",
        "/users",
        "/inventory",
        "/settings",
        "/backups",
        "/auth/me",
    ],
)
def test_guest(client, path):
    client.cookies.clear()
    assert client.get(path).status_code == 401


def test_auth(client):
    data = dict(username="student", password="Example55")
    assert (
        client.post("/auth/register", json=dict(**data, role="admin")).status_code
        == 422
    )
    assert client.post("/auth/register", json=data).status_code == 201
    assert client.post("/auth/register", json=data).status_code == 409
    assert (
        client.post("/auth/login", json={**data, "password": "badpass1"}).status_code
        == 401
    )
    assert client.post("/auth/login", json=data).json()["role"] == "user"
    t = client.cookies.get("sid")
    assert client.post("/auth/logout").status_code == 204
    assert client.get("/auth/me", headers={"Cookie": "sid=" + t}).status_code == 401


@pytest.mark.parametrize("role,status", [("analyst", 200), ("user", 403)])
def test_roles(login, role, status):
    c = login(role)
    assert c.get("/settings").status_code == status
    assert c.put("/settings", json={}).status_code == 403
    for path in ["/users", "/audit-log", "/backups", "/inventory?uid=1"]:
        assert c.get(path).status_code == 403
    assert c.get("/scenarios/1").status_code == 404


@pytest.mark.parametrize(
    "key,value",
    [
        ("name", ""),
        ("data_volume_gb", -1),
        ("storage_period_months", 0),
        ("growth_rate", 2),
        ("growth_rate", -1),
        ("excess_share", 2),
        ("storage_period_months", 601),
    ],
)
def test_invalid(login, key, value):
    assert login().post("/scenarios", json={**sample, key: value}).status_code == 422


def test_calculation(login):
    c = login()
    sid = c.post("/scenarios", json=sample).json()["id"]
    p = f"/scenarios/{sid}"
    assert c.post(p + "/calculate").status_code == 409
    assert c.put(p, json={**sample, "excess_share": 0.5}).status_code == 200
    local = dict(storage_type="local", equipment_cost=25)
    cloud = dict(storage_type="cloud", cloud_price_per_gb_month=10)
    assert (
        c.post(p + "/options", json={**cloud, "equipment_cost": 1}).status_code == 422
    )
    oid = c.post(p + "/options", json=local).json()["id"]
    assert c.post(p + "/calculate").json()["recommendation"]["winner"] is None
    c.post(p + "/options", json=cloud)
    assert c.get(p + "/results").status_code == 404
    assert c.post(p + "/calculate").status_code == 200
    advice = c.get(p + "/recommendation").json()
    assert advice["winner"] == "local" and advice["crossings"] == [3]
    report = c.get(p + "/export").json()
    assert float(report["results"][1]["impact"]["potential_saving"]) == 20
    url = p + "/options/" + str(oid)
    assert c.put(url, json={**local, "equipment_cost": 40}).status_code == 200
    assert c.post(p + "/calculate").json()["recommendation"]["winner"] is None
    assert c.delete(url + "?confirm=true").status_code == 204
    c.post(p + "/calculate")
    assert c.delete(p).status_code == 409
    assert c.delete(p + "?confirm=true").status_code == 204
    with sqlite3.connect(ROOT / "test.db") as db:
        for table in ["storage_options", "calculation_results"]:
            assert not db.execute(
                f"SELECT id FROM {table} WHERE scenario_id=?", (sid,)
            ).fetchall()


def test_users(login):
    c = login("admin")
    data = dict(username="tester", password="Example44")
    user = c.post("/users", json=data).json()
    assert "password_hash" not in user
    url = "/users/" + str(user["id"])
    assert (
        c.put(url, json=dict(**data, role="analyst", is_active=False)).status_code
        == 200
    )
    assert c.delete(url + "?confirm=true").status_code == 204
    assert c.delete("/users/1?confirm=true").status_code == 409
    assert c.put("/settings", json={"dark_days": 60}).json()["dark_days"] == 60
    assert c.get("/audit-log").json()[0]["action"] == "Настройка"
    assert c.get("/about").json()["author"].startswith("Кикеева")
    assert len(c.get("/users").json()) >= 3


def test_inventory(login):
    c = login("admin")
    assert c.post("/inventory/scan").json()["added"] == 0
    snap = c.get("/inventory").json()
    assert snap["stats"]["duplicate"] == 0.25
    assert snap["stats"]["version"] == 0.25
    assert snap["stats"]["excess"] > 0
    assert c.post("/backups?kind=delta").status_code == 409
    full = c.post("/backups?kind=full").json()["name"]
    x = snap["items"][0]
    url = "/inventory/" + str(x["id"])
    original = c.get(url + "/download").content
    assert (
        c.put(
            url,
            json=dict(name="Архив", category="Учебные", department="ИТ", archived=True),
        ).status_code
        == 200
    )
    delta = c.post("/backups?kind=delta").json()
    assert delta["changed"] == 1
    assert c.delete(url).status_code == 409
    assert c.delete(url + "?confirm=true").status_code == 204
    assert len(c.get("/inventory").json()["items"]) == 3
    assert c.get("/backups").json()[0] == delta["name"]
    p = "/backups/" + delta["name"]
    assert c.post(p + "/verify").json()["verified"] == 4
    assert c.post(p + "/restore?confirm=true").status_code == 200
    items = c.get("/inventory").json()["items"]
    assert len(items) == 4
    assert c.get("/inventory/" + str(items[0]["id"]) + "/download").content == original
    (ROOT / "backups" / "1" / (full + ".bak")).write_bytes(b"corrupt")
    assert c.post(p + "/restore?confirm=true").status_code == 409
    assert len(c.get("/inventory").json()["items"]) == 4
