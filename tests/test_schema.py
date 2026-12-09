from decimal import Decimal

import pytest
from pydantic import ValidationError

from catalog_ingest.schema import CatalogItem, Modifier, Money


def item(**over):
    base = dict(source="s", item_id="1", name="Tea", price=Money(amount=Decimal("10"), currency="INR"), available=True)
    base.update(over)
    return CatalogItem(**base)


def test_valid_item_rounds_to_cents():
    assert item().price.amount == Decimal("10.00")


def test_item_price_must_be_positive():
    with pytest.raises(ValidationError):
        item(price=Money(amount=Decimal("0"), currency="INR"))
    with pytest.raises(ValidationError):
        Money(amount=Decimal("-1"), currency="INR")


def test_more_than_two_decimals_rejected():
    with pytest.raises(ValidationError):
        Money(amount=Decimal("1.999"), currency="INR")


def test_currency_must_be_iso_code():
    with pytest.raises(ValidationError):
        Money(amount=Decimal("1"), currency="rupees")


def test_modifier_currency_must_match_item():
    with pytest.raises(ValidationError):
        item(modifiers=(Modifier(name="Cheese", price=Money(amount=Decimal("1"), currency="USD")),))


def test_unknown_fields_are_not_allowed():
    with pytest.raises(ValidationError):
        item(colour="red")


def test_content_hash_ignores_source_but_not_price():
    assert item(source="a").content_hash() == item(source="b").content_hash()
    assert item().content_hash() != item(price=Money(amount=Decimal("11"), currency="INR")).content_hash()
