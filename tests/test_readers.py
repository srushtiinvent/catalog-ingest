import pytest

from catalog_ingest.config import FieldMap, SourceConfig
from catalog_ingest.readers import SourceFormatError, get_path, leaf_paths, read_records


def cfg(fmt, records_path=None):
    return SourceConfig(name="t", format=fmt, location="x", records_path=records_path,
                        fields=FieldMap(item_id="id", name="name", price="price"))


def test_csv_rows_get_line_numbers_and_bad_rows_are_flagged():
    text = "id,name,price\n1,Tea,10\n2,Coffee\n\n   \n3,Cake,50,extra\n4,\"Bun, sweet\",20\n"
    recs = read_records(text, cfg("csv"))
    assert [(r.location, r.error) for r in recs] == [
        ("line 2", None),
        ("line 3", "row has 2 fields, header has 3"),
        ("line 6", "row has 4 fields, header has 3"),
        ("line 7", None),
    ]
    assert recs[3].data["name"] == "Bun, sweet"


def test_csv_without_header_fails_the_source():
    with pytest.raises(SourceFormatError):
        read_records("", cfg("csv"))


def test_json_records_path_and_non_objects():
    text = '{"data": {"items": [{"id": 1}, "oops", 5]}}'
    recs = read_records(text, cfg("json", "data.items"))
    assert [(r.location, r.error) for r in recs] == [
        ("data.items[0]", None),
        ("data.items[1]", "expected an object, found str"),
        ("data.items[2]", "expected an object, found int"),
    ]


def test_invalid_json_reports_position():
    with pytest.raises(SourceFormatError, match="line 2"):
        read_records('{"data":\n  [1, 2', cfg("json", "data"))


def test_json_records_path_must_be_a_list():
    with pytest.raises(SourceFormatError, match="expected a list"):
        read_records('{"data": {"items": {}}}', cfg("json", "data.items"))


def test_xml_attributes_and_children_are_flattened():
    text = '<feed><item sku="7"><name> Tea </name><mrp currency="INR">10</mrp></item><other/></feed>'
    [rec] = read_records(text, cfg("xml", "item"))
    assert rec.location == "<item> #1"
    assert rec.data == {"@sku": "7", "name": "Tea", "mrp": "10", "mrp@currency": "INR"}


def test_malformed_xml_fails_the_source_with_position():
    with pytest.raises(SourceFormatError, match="line 1"):
        read_records("<feed><item></feed>", cfg("xml"))


def test_xml_doctype_is_refused():
    with pytest.raises(SourceFormatError, match="DOCTYPE"):
        read_records('<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><feed/>', cfg("xml"))


def test_get_path_and_leaf_paths():
    d = {"price": {"amount": 5, "currency": "INR"}, "a.b": 1, "tags": [1, 2]}
    assert get_path(d, "price.amount") == 5
    assert get_path(d, "a.b") == 1
    assert get_path(d, "price.missing") is None
    assert leaf_paths(d) == {"price.amount", "price.currency", "a.b", "tags"}
