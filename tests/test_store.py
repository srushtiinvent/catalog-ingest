from decimal import Decimal

from catalog_ingest.schema import CatalogItem, Money
from catalog_ingest.store import RejectedRow, RunRecord, Store


def item(item_id, price="10"):
    return CatalogItem(source="s", item_id=item_id, name=f"Item {item_id}",
                       price=Money(amount=Decimal(price), currency="INR"), available=True)


def test_second_identical_run_changes_nothing(tmp_path):
    st = Store(tmp_path / "c.db")
    first = st.apply("s", "r1", [item("1"), item("2")], keep=set())
    again = st.apply("s", "r2", [item("1"), item("2")], keep=set())
    assert (first.inserted, again.inserted, again.updated, again.unchanged) == (2, 0, 0, 2)
    assert len(st.items("s")) == 2


def test_changed_item_is_updated_and_missing_item_removed(tmp_path):
    st = Store(tmp_path / "c.db")
    st.apply("s", "r1", [item("1"), item("2")], keep=set())
    c = st.apply("s", "r2", [item("1", "12")], keep=set())
    assert (c.updated, c.removed) == (1, 1)
    assert [i["item_id"] for i in st.items("s")] == ["1"]
    assert st.items("s")[0]["price"] == "12.00"
    # it comes back when the partner lists it again
    back = st.apply("s", "r3", [item("1", "12"), item("2")], keep=set())
    assert back.updated == 1 and len(st.items("s")) == 2


def test_rejected_items_are_not_removed(tmp_path):
    st = Store(tmp_path / "c.db")
    st.apply("s", "r1", [item("1"), item("2")], keep=set())
    c = st.apply("s", "r2", [item("1")], keep={"2"})
    assert c.removed == 0 and len(st.items("s")) == 2


def test_failed_write_rolls_back(tmp_path, monkeypatch):
    st = Store(tmp_path / "c.db")
    st.apply("s", "r1", [item("1")], keep=set())

    class Boom(CatalogItem):
        def content_hash(self):
            raise RuntimeError("disk full")

    bad = Boom(**item("2").model_dump())
    try:
        st.apply("s", "r2", [item("1", "99"), bad], keep=set())
    except RuntimeError:
        pass
    assert st.items("s")[0]["price"] == "10.00"  # the price change in the same run was rolled back
    assert len(st.items("s")) == 1


def test_run_history_and_rejections(tmp_path):
    st = Store(tmp_path / "c.db")
    st.record_run(RunRecord("r1", "s", "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z", "ok", None, {"rows_read": 3}),
                  [RejectedRow("line 4", "invalid_price", "price", "price 'abc' is not a number", {"Price": "abc"})])
    run = st.last_run("s")
    assert run.status == "ok" and run.metrics == {"rows_read": 3}
    assert st.rejections("r1") == [{"location": "line 4", "code": "invalid_price", "field": "price",
                                    "message": "price 'abc' is not a number", "raw": {"Price": "abc"}}]
    assert st.ping()
