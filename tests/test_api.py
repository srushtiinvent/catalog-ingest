import os
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["CATALOG_NO_APP"] = "1"  # don't build the module-level app against the repo's own database
from catalog_ingest.api import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def client(tmp_path):
    shutil.copy(ROOT / "sources.toml", tmp_path / "sources.toml")
    shutil.copytree(ROOT / "fixtures", tmp_path / "fixtures")
    with TestClient(create_app(str(tmp_path / "sources.toml"))) as c:
        c.root = tmp_path
        yield c


def test_health_get_and_head(client):
    assert client.get("/api/health").json() == {"ok": True, "db": "ok"}
    assert client.head("/api/health").status_code == 200


def test_status_after_startup_run(client):
    body = client.get("/api/status").json()
    assert body["ok"] is True
    by_name = {s["name"]: s for s in body["sources"]}
    assert by_name["freshmart"]["items"] == 10
    assert by_name["freshmart"]["last_run"]["metrics"]["rejected"] == 6
    assert by_name["wellcare"]["healthy"] and not by_name["wellcare"]["stale"]


def test_failed_source_makes_status_unhealthy(client):
    (client.root / "fixtures" / "freshmart_catalog.json").write_text("{broken", encoding="utf-8")
    client.post("/api/run")
    by_name = {s["name"]: s for s in client.get("/api/status").json()["sources"]}
    assert by_name["freshmart"]["healthy"] is False
    assert by_name["freshmart"]["last_run"]["status"] == "failed"
    assert by_name["freshmart"]["items"] == 10  # the last good catalog is still there
    assert by_name["spice_route"]["healthy"] is True


def test_rejections_items_and_feed(client):
    rej = client.get("/api/sources/wellcare/rejections").json()["rejections"]
    assert len(client.get("/api/sources/wellcare/rejections?limit=2").json()["rejections"]) == 2
    assert len(rej) == 6 and {"location", "code", "message", "raw"} <= set(rej[0])
    assert len(client.get("/api/sources/spice_route/items").json()["items"]) == 14
    assert client.get("/api/sources/spice_route/feed?lines=2").json()["text"].startswith("SKU,Item Name")
    assert client.get("/api/sources/nope/items").status_code == 404


def test_check_one_record(client):
    r = client.post("/api/check", json={"source": "freshmart", "record": {
        "productId": 1, "title": "Milk", "price": {"amount_minor": 5400, "currency": "INR"}, "stock_status": "LOW_STOCK"}})
    assert r.json()["ok"] is True and r.json()["item"]["available"] is True
    bad = client.post("/api/check", json={"source": "freshmart", "record": {"productId": 1, "title": "Milk"}}).json()
    assert bad == {"ok": False, "code": "missing_field", "field": "price", "message": "price is missing"}


def test_run_is_rate_limited(client):
    codes = [client.post("/api/run").status_code for _ in range(7)]
    assert codes[:6] == [200] * 6 and codes[6] == 429


def test_rejections_name_the_item(client):
    by_loc = {r["location"]: r["label"] for r in client.get("/api/sources/spice_route/rejections").json()["rejections"]}
    assert by_loc["line 7"] == "Masala Chaas"
    assert by_loc["line 12"] == "Raita"          # broken row: what it did contain is kept
    by_loc = {r["location"]: r["label"] for r in client.get("/api/sources/wellcare/rejections").json()["rejections"]}
    assert by_loc["<item> #4"] == "WC-1004"      # no name, so the id is used
    assert by_loc["<item> #6"] == "Vitamin C 500mg (Pack of 60)"
    fm = {r["location"]: r["label"] for r in client.get("/api/sources/freshmart/rejections").json()["rejections"]}
    assert fm["data.products[8]"] is None        # not an object: nothing to name


def test_check_rejects_a_category_the_partner_does_not_have(client):
    rec = {"SKU": "SR-1", "Item Name": "Paneer Tikka", "Price (INR)": "249", "In Stock": "yes"}
    ok = client.post("/api/check", json={"source": "spice_route", "record": {**rec, "Category": "mains"}}).json()
    assert ok["ok"] is True and ok["item"]["category"] == "Mains"
    bad = client.post("/api/check", json={"source": "spice_route", "record": {**rec, "Category": "Main c"}}).json()
    assert bad["ok"] is False and bad["code"] == "unknown_category"
    status = client.get("/api/status").json()
    assert "Starters" in next(s for s in status["sources"] if s["name"] == "spice_route")["categories"]


def test_sandbox_endpoints(client):
    start = client.get("/api/sources/wellcare/sandbox").json()
    assert [c["key"] for c in start["columns"]][:3] == ["item_id", "name", "price"] and len(start["rows"]) == 15
    rows = [dict(r) for r in start["rows"]]
    rows[0]["mrp"] = "35.00"
    r = client.post("/api/sandbox", json={"source": "wellcare", "rows": rows}).json()
    assert r["status"] == "ok" and r["counts"]["updated"] == 1 and r["updated"][0]["changes"][0]["after"] == "35.00"
    again = client.post("/api/sandbox", json={"source": "wellcare", "previous": rows, "rows": rows}).json()
    assert again["counts"]["updated"] == 0 and again["counts"]["unchanged"] == 9
    too_big = client.post("/api/sandbox", json={"source": "wellcare", "rows": [{"name": "x" * 400}]})
    assert too_big.status_code == 422
