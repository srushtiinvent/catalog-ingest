from decimal import Decimal

import pytest

from catalog_ingest.config import FieldMap, SourceConfig
from catalog_ingest.normalize import (Rejection, normalize, parse_amount, parse_available, parse_category,
                                      parse_modifiers)


def cfg(**over):
    base = dict(name="t", format="csv", location="x", currency="INR",
                fields=FieldMap(item_id="id", name="name", price="price", available="avail", modifiers="mods"))
    base.update(over)
    return SourceConfig(**base)


@pytest.mark.parametrize("raw, unit, expected", [
    ("₹ 249.00", "major", "249.00"),
    ("Rs. 279", "major", "279.00"),
    ("1,099", "major", "1099.00"),
    ("12,345.50", "major", "12345.50"),
    (45, "major", "45.00"),
    (19.99, "major", "19.99"),
    ("27500", "minor", "275.00"),
    (4000, "minor", "40.00"),
    ("250.990", "major", "250.99"),
])
def test_prices_from_partner_formats(raw, unit, expected):
    assert parse_amount(raw, unit, "price") == Decimal(expected)


@pytest.mark.parametrize("raw, unit, fragment", [
    (None, "major", "missing"),
    ("  ", "major", "missing"),
    ("abc", "major", "not a number"),
    ("N/A", "major", "not a number"),
    ("12,50", "major", "ambiguous"),
    ("-20", "major", "negative"),
    ("250.999", "major", "more than 2 decimal places"),
    (89999.5, "minor", "whole number of minor units"),
    (True, "major", "boolean"),
])
def test_bad_prices_are_rejected_with_a_reason(raw, unit, fragment):
    with pytest.raises(Rejection) as e:
        parse_amount(raw, unit, "price")
    assert fragment in e.value.message


def test_availability_words_partner_map_and_default():
    c = cfg(availability={"LOW_STOCK": True})
    assert parse_available("Yes", c) is True
    assert parse_available("OUT_OF_STOCK", c) is False
    assert parse_available(" Active ", c) is True
    assert parse_available("low_stock", c) is True
    with pytest.raises(Rejection, match="not a recognised value"):
        parse_available("maybe", c)
    with pytest.raises(Rejection, match="no default"):
        parse_available(None, c)
    assert parse_available(None, cfg(default_available=True)) is True


def test_modifiers_text_both_separators_and_list_form():
    mods = parse_modifiers("Extra cheese:30; Mint chutney:0 | Garlic:10", cfg(), "INR")
    assert [(m.name, m.price.amount) for m in mods] == [("Extra cheese", 30), ("Mint chutney", 0), ("Garlic", 10)]
    listed = parse_modifiers([{"label": "Gift wrap", "price_minor": 2000}],
                             cfg(price_unit="minor", modifier_name="label", modifier_price="price_minor"), "INR")
    assert listed[0].name == "Gift wrap" and listed[0].price.amount == Decimal("20.00")


def test_bad_modifier_rejects_the_item():
    with pytest.raises(Rejection, match="Extra ghee") as e:
        parse_modifiers("Extra ghee:abc", cfg(), "INR")
    assert e.value.code == "invalid_modifier"
    with pytest.raises(Rejection, match="no price"):
        parse_modifiers("Extra ghee", cfg(), "INR")


def test_normalize_full_record():
    item = normalize({"id": " SR-1 ", "name": "  Chicken   65 ", "price": "Rs. 279", "avail": "Y", "mods": ""}, cfg())
    assert (item.item_id, item.name, item.price.amount, item.price.currency, item.category, item.available) == \
        ("SR-1", "Chicken 65", Decimal("279.00"), "INR", "uncategorized", True)


def test_float_ids_from_json_become_integers():
    item = normalize({"id": 50014.0, "name": "Milk", "price": "30", "avail": "yes"}, cfg())
    assert item.item_id == "50014"


@pytest.mark.parametrize("record, code, field", [
    ({"name": "Tea", "price": "10", "avail": "yes"}, "missing_field", "item_id"),
    ({"id": "1", "name": "  ", "price": "10", "avail": "yes"}, "missing_field", "name"),
    ({"id": "1", "name": "Tea", "price": "0", "avail": "yes"}, "schema", "price"),
])
def test_rejection_codes(record, code, field):
    with pytest.raises(Rejection) as e:
        normalize(record, cfg())
    assert (e.value.code, e.value.field) == (code, field)


def test_currency_per_record_must_match_source():
    c = cfg(fields=FieldMap(item_id="id", name="name", price="p.amount", currency="p.currency", available="avail"))
    ok = normalize({"id": "1", "name": "Tea", "p": {"amount": "10", "currency": "inr"}, "avail": "yes"}, c)
    assert ok.price.currency == "INR"
    with pytest.raises(Rejection) as e:
        normalize({"id": "1", "name": "Tea", "p": {"amount": "10", "currency": "USD"}, "avail": "yes"}, c)
    assert e.value.code == "currency_mismatch"


def test_category_matches_the_allowed_list_ignoring_case_and_spacing():
    c = cfg(categories=["Main Course", "Starters"])
    assert parse_category("  main   COURSE ", c) == "Main Course"
    assert parse_category("Starters", c) == "Starters"


@pytest.mark.parametrize("raw", ["Main c", "Mains", "Dessert"])
def test_category_not_on_the_list_is_rejected(raw):
    with pytest.raises(Rejection) as e:
        parse_category(raw, cfg(categories=["Main Course", "Starters"]))
    assert (e.value.code, e.value.field) == ("unknown_category", "category")


def test_missing_category_is_uncategorized_and_no_list_accepts_any_text():
    assert parse_category(None, cfg(categories=["Starters"])) == "uncategorized"
    assert parse_category("  ", cfg(categories=["Starters"])) == "uncategorized"
    assert parse_category("Whatever", cfg()) == "Whatever"
