"""End-to-end runs over the messy fixtures in fixtures/ (the same files the README describes)."""
import csv
import json
import shutil
from pathlib import Path

import pytest

from catalog_ingest.config import load_config
from catalog_ingest.pipeline import check_record, ingest, ingest_all
from catalog_ingest.store import Store

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def env(tmp_path):
    """The real sources.toml and fixtures, copied so tests can edit feeds freely."""
    shutil.copy(ROOT / "sources.toml", tmp_path / "sources.toml")
    shutil.copytree(ROOT / "fixtures", tmp_path / "fixtures")
    config = load_config(tmp_path / "sources.toml")
    return config, Store(config.path(config.settings.db_path))


def counts(result):
    m = result.run.metrics
    return result.run.status, m["rows_read"], m["accepted"], m["rejected"]


def test_fixture_counts(env):
    config, store = env
    by_source = {r.run.source: counts(r) for r in ingest_all(config, store)}
    assert by_source == {
        "spice_route": ("ok", 25, 14, 11),
        "freshmart": ("ok", 16, 10, 6),
        "wellcare": ("ok", 15, 9, 6),
    }


def test_every_rejection_has_location_code_and_reason_in_the_report(env):
    config, store = env
    result = ingest(config.source("spice_route"), config, store)
    with result.report_path.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 11
    assert all(r["location"].startswith("line ") and r["code"] and r["message"] for r in rows)
    by_line = {r["location"]: (r["code"], r["message"]) for r in rows}
    assert by_line["line 7"] == ("invalid_price", "price 'abc' is not a number")
    assert by_line["line 12"] == ("malformed_row", "row has 4 fields, header has 8")
    assert by_line["line 8"][0] == "duplicate"
    assert by_line["line 16"][0] == "duplicate_conflict"


def test_rerun_is_idempotent(env):
    config, store = env
    first = ingest_all(config, store)
    second = ingest_all(config, store)
    for a, b in zip(first, second):
        assert b.run.metrics["inserted"] == 0 and b.run.metrics["updated"] == 0
        assert b.run.metrics["unchanged"] == a.run.metrics["inserted"]
    assert len(store.items("spice_route")) == 14


def test_price_change_and_removed_item(env):
    config, store = env
    src = config.source("spice_route")
    ingest(src, config, store)
    feed = config.path(src.location)
    lines = feed.read_text(encoding="utf-8-sig").splitlines()
    lines = [l.replace("SR-020,Filter Coffee,Beverages,49", "SR-020,Filter Coffee,Beverages,55") for l in lines]
    lines = [l for l in lines if not l.startswith("SR-019,")]  # partner stopped listing Masala Dosa
    feed.write_text("\n".join(lines) + "\n", encoding="utf-8")
    m = ingest(src, config, store).run.metrics
    assert (m["updated"], m["removed"], m["unchanged"]) == (1, 1, 12)
    coffee = [i for i in store.items("spice_route") if i["item_id"] == "SR-020"][0]
    assert coffee["price"] == "55.00"


def test_rejected_row_does_not_remove_the_existing_item(env):
    config, store = env
    src = config.source("spice_route")
    ingest(src, config, store)
    feed = config.path(src.location)
    text = feed.read_text(encoding="utf-8-sig").replace("SR-020,Filter Coffee,Beverages,49", "SR-020,Filter Coffee,Beverages,oops")
    feed.write_text(text, encoding="utf-8")
    m = ingest(src, config, store).run.metrics
    assert m["removed"] == 0
    assert "SR-020" in {i["item_id"] for i in store.items("spice_route")}


def test_too_many_rejections_blocks_the_run_and_keeps_the_catalog(env):
    config, store = env
    src = config.source("wellcare")
    ingest(src, config, store)
    feed = config.path(src.location)
    feed.write_text(feed.read_text(encoding="utf-8").replace("<mrp>", "<price>").replace("</mrp>", "</price>"), encoding="utf-8")
    result = ingest(src, config, store)  # partner renamed <mrp> to <price>: every row loses its price
    assert result.run.status == "blocked" and "100% of rows were rejected" in result.run.error
    assert len(store.items("wellcare")) == 9  # nothing removed
    assert result.run.metrics["unmapped_fields"]["price"] == 15  # the new field name shows up here


def test_unreadable_feed_fails_that_source_only(env):
    config, store = env
    config.path(config.source("freshmart").location).write_text('{"data": {"products": [', encoding="utf-8")
    results = {r.run.source: r for r in ingest_all(config, store)}
    assert results["freshmart"].run.status == "failed" and "invalid JSON" in results["freshmart"].run.error
    assert results["spice_route"].ok and results["wellcare"].ok
    assert store.last_run("freshmart").status == "failed"


def test_empty_feed_is_blocked(env):
    config, store = env
    config.path(config.source("freshmart").location).write_text(json.dumps({"data": {"products": []}}), encoding="utf-8")
    result = ingest(config.source("freshmart"), config, store)
    assert result.run.status == "blocked" and "no records" in result.run.error


def test_unmapped_fields_are_counted(env):
    config, store = env
    m = ingest(config.source("wellcare"), config, store).run.metrics
    assert m["unmapped_fields"]["rx_required"] == 6


def test_check_record_for_the_website(env):
    config, _ = env
    src = config.source("spice_route")
    good = check_record(src, {"SKU": "X1", "Item Name": "Tea", "Price (INR)": "₹20", "In Stock": "yes"})
    bad = check_record(src, {"SKU": "X1", "Item Name": "Tea", "Price (INR)": "twenty", "In Stock": "yes"})
    assert good["ok"] and good["item"]["price"] == {"amount": "20.00", "currency": "INR"}
    assert not bad["ok"] and bad["code"] == "invalid_price"
