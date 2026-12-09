"""The one catalog shape every partner feed is normalised into.

Validation here is the last line of defence: normalise.py turns messy partner values
into these types, and anything that still doesn't fit is rejected, never stored.
"""
from __future__ import annotations

import hashlib
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CENT = Decimal("0.01")


class Money(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    amount: Decimal = Field(ge=0)
    currency: str = Field(pattern=r"^[A-Z]{3}$")  # ISO 4217 code, e.g. INR

    @field_validator("amount")
    @classmethod
    def two_decimal_places(cls, v: Decimal) -> Decimal:
        if v != v.quantize(CENT):
            raise ValueError("amount has more than 2 decimal places")
        return v.quantize(CENT)


class Modifier(BaseModel):
    """An add-on or option, e.g. "Extra cheese" for 30 INR."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    price: Money


class CatalogItem(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source: str = Field(min_length=1)
    item_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=200)
    price: Money
    category: str = Field(default="uncategorized", min_length=1, max_length=100)
    available: bool
    modifiers: tuple[Modifier, ...] = ()

    @field_validator("price")
    @classmethod
    def item_price_positive(cls, v: Money) -> Money:
        if v.amount <= 0:
            raise ValueError("item price must be greater than 0")
        return v

    @model_validator(mode="after")
    def modifiers_share_currency(self) -> "CatalogItem":
        for m in self.modifiers:
            if m.price.currency != self.price.currency:
                raise ValueError(f"modifier {m.name!r} is priced in {m.price.currency}, item in {self.price.currency}")
        return self

    def content_hash(self) -> str:
        """Stable fingerprint of everything except the source, used to skip unchanged rows."""
        body = self.model_dump_json(exclude={"source"})
        return hashlib.sha256(body.encode()).hexdigest()
