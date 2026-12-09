import pytest

from catalog_ingest import sandbox
from catalog_ingest.config import load_config


@pytest.fixture
def cfg():
    return load_config("sources.toml")


def rows_for(cfg, name):
    return sandbox.starting_rows(cfg.source(name), cfg)


def test_unchanged_feed_changes_nothing(cfg):
    for name in ("spice_route", "freshmart", "wellcare"):
        rows = rows_for(cfg, name)
        r = sandbox.run(cfg.source(name), rows, rows)
        assert r["status"] == "ok" and r["counts"]["inserted"] == r["counts"]["updated"] == r["counts"]["removed"] == 0
        assert not r["inserted"] and not r["updated"] and not r["removed"]


def test_edits_show_as_insert_update_remove_and_reject(cfg):
    src = cfg.source("spice_route")
    before = rows_for(cfg, "spice_route")
    rows = [dict(r) for r in before]
    kulfi = next(r for r in rows if r["Item Name"] == "Kulfi")
    kulfi["In Stock"] = "yes"                                   # was "maybe": rejected, now accepted
    paneer = next(r for r in rows if r["SKU"] == "SR-001")
    paneer["Price (INR)"] = "259"
    rows = [r for r in rows if r["Item Name"] != "Chicken Biryani"]  # partner stops selling it
    rows.append({"SKU": "SR-900", "Item Name": "Rasmalai", "Price (INR)": "120", "Category": "desserts",
                 "In Stock": "yes", "Add-ons": ""})
    rows.append({"SKU": "SR-901", "Item Name": "Kheer", "Price (INR)": "abc", "Category": "Desserts",
                 "In Stock": "yes", "Add-ons": ""})
    r = sandbox.run(src, before, rows)
    assert r["status"] == "ok"
    assert sorted(i["name"] for i in r["inserted"]) == ["Kulfi", "Rasmalai"]
    assert next(i for i in r["inserted"] if i["name"] == "Rasmalai")["category"] == "Desserts"
    [upd] = r["updated"]
    assert upd["name"] == "Paneer Tikka" and upd["changes"] == [{"field": "price", "before": "249.00", "after": "259.00"}]
    assert [i["name"] for i in r["removed"]] == ["Chicken Biryani"]
    bad = next(x for x in r["rejected"] if x["label"] == "Kheer")
    assert bad["code"] == "invalid_price" and bad["location"].startswith("row ") and bad["new"] is True
    assert [x["label"] for x in r["rejected"] if x["new"]] == ["Kheer"]   # the sample's own broken rows aren't "new"


def test_json_options_survive_the_table(cfg):
    rows = rows_for(cfg, "freshmart")
    assert any(r["options"].startswith("[") for r in rows)
    r = sandbox.run(cfg.source("freshmart"), rows, rows)
    assert r["counts"]["unchanged"] == 10


def test_a_mostly_broken_feed_is_blocked_and_reports_no_changes(cfg):
    before = rows_for(cfg, "wellcare")
    broken = [{**r, "mrp": ""} for r in before]
    r = sandbox.run(cfg.source("wellcare"), before, broken)
    assert r["status"] == "blocked" and r["counts"] is None
    assert not r["inserted"] and not r["updated"] and not r["removed"]
