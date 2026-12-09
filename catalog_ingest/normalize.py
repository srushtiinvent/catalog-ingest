"""Turn one raw partner record into a CatalogItem, or explain exactly why not.

Every failure raises Rejection with a stable code (for counting and alerting), the
field it concerns, and a message a person can act on.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation
from typing import Any

from pydantic import ValidationError

from .config import SourceConfig
from .readers import get_path
from .schema import CatalogItem, Modifier, Money


class Rejection(Exception):
    def __init__(self, code: str, field: str | None, message: str):
        super().__init__(message)
        self.code, self.field, self.message = code, field, message


TRUE_WORDS = {"true", "yes", "y", "1", "in stock", "in_stock", "instock", "available", "active"}
FALSE_WORDS = {"false", "no", "n", "0", "out of stock", "out_of_stock", "outofstock", "unavailable",
               "inactive", "discontinued", "sold out"}

_CURRENCY_MARK = re.compile(r"^(?:₹|rs\.?|inr|\$|usd|€|eur)\s*|\s*(?:₹|rs\.?|inr|\$|usd|€|eur)$", re.I)
_THOUSANDS = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?")
_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def clean_text(v: Any) -> str | None:
    """Trim and collapse whitespace; empty means missing."""
    if v is None:
        return None
    s = " ".join(str(v).split())
    return s or None


def parse_id(v: Any) -> str:
    if isinstance(v, float) and v.is_integer():
        v = int(v)  # JSON exporters sometimes write 50014 as 50014.0
    s = clean_text(v)
    if s is None:
        raise Rejection("missing_field", "item_id", "item id is missing")
    return s


def parse_amount(v: Any, unit: str, field: str) -> Decimal:
    """Price in major units (rupees, dollars). unit="minor" means the partner sends paise/cents."""
    if v is None or (isinstance(v, str) and not v.strip()):
        raise Rejection("missing_field", field, f"{field} is missing")
    if isinstance(v, bool):
        raise Rejection("invalid_price", field, f"{field} is a boolean ({v})")
    if isinstance(v, int):
        d = Decimal(v)
    elif isinstance(v, float):
        d = Decimal(str(v))
    else:
        s = _CURRENCY_MARK.sub("", str(v).strip()).strip()
        negative = s.startswith("-")
        s = s.lstrip("-").strip()
        if _THOUSANDS.fullmatch(s):
            s = s.replace(",", "")
        elif "," in s:
            raise Rejection("invalid_price", field,
                            f"{field} {v!r} is ambiguous: the comma could be a thousands or a decimal separator")
        if not _NUMBER.fullmatch(s):
            raise Rejection("invalid_price", field, f"{field} {v!r} is not a number")
        try:
            d = Decimal(s)
        except InvalidOperation:  # pragma: no cover - the regex already guarantees a number
            raise Rejection("invalid_price", field, f"{field} {v!r} is not a number")
        if negative:
            d = -d
    if d < 0:
        raise Rejection("invalid_price", field, f"{field} {v!r} is negative")
    if unit == "minor":
        if d != d.to_integral_value():
            raise Rejection("invalid_price", field, f"{field} {v!r} should be a whole number of minor units (paise/cents)")
        d = d / 100
    if d != d.quantize(Decimal("0.01")):
        raise Rejection("invalid_price", field, f"{field} {v!r} has more than 2 decimal places")
    return d.quantize(Decimal("0.01"))


def parse_currency(v: Any, cfg: SourceConfig) -> str:
    s = clean_text(v)
    cur = s.upper() if s else cfg.currency
    if not cur:
        raise Rejection("missing_field", "currency", "currency is missing and the source has no default currency")
    if not re.fullmatch(r"[A-Z]{3}", cur):
        raise Rejection("invalid_currency", "currency", f"currency {v!r} is not a 3-letter ISO code")
    if cfg.currency and cur != cfg.currency:
        raise Rejection("currency_mismatch", "currency", f"currency {cur} does not match this source's currency {cfg.currency}")
    return cur


def parse_category(v: Any, cfg: SourceConfig) -> str:
    """Match the partner's category to the source's allowed list, ignoring case and spacing.

    A missing category is stored as "uncategorized": the item is still sellable, and the
    gap shows up in the catalog. A category that is present but not on the list is rejected,
    because a typo ("Main c") would otherwise create a new menu section.
    """
    s = clean_text(v)
    if s is None:
        return "uncategorized"
    if cfg.categories is None:
        return s
    key = " ".join(s.split()).casefold()
    for allowed in cfg.categories:
        if " ".join(allowed.split()).casefold() == key:
            return allowed
    raise Rejection("unknown_category", "category",
                    f"category {s!r} is not one of {cfg.name}'s categories: {', '.join(cfg.categories)}")


def parse_available(v: Any, cfg: SourceConfig) -> bool:
    if v is None or (isinstance(v, str) and not v.strip()):
        if cfg.default_available is None:
            raise Rejection("missing_field", "available", "availability is missing and the source has no default")
        return cfg.default_available
    if isinstance(v, bool):
        return v
    word = " ".join(str(v).split()).lower()
    custom = {k.lower(): val for k, val in cfg.availability.items()}
    if word in custom:
        return custom[word]
    if word in TRUE_WORDS:
        return True
    if word in FALSE_WORDS:
        return False
    raise Rejection("invalid_availability", "available", f"availability {v!r} is not a recognised value")


def parse_modifiers(v: Any, cfg: SourceConfig, currency: str) -> tuple[Modifier, ...]:
    """CSV: "Extra cheese:30; Mint chutney:0" (";" or "|" between items). JSON: list of objects."""
    if v is None or v == "" or v == []:
        return ()
    pairs: list[tuple[Any, Any]] = []
    if isinstance(v, str):
        for part in re.split(r"[;|]", v):
            part = part.strip()
            if not part:
                continue
            if ":" not in part:
                raise Rejection("invalid_modifier", "modifiers", f"modifier {part!r} has no price (expected name:price)")
            name, price = part.rsplit(":", 1)
            pairs.append((name, price))
        unit = "major"
    elif isinstance(v, list):
        for m in v:
            if not isinstance(m, dict):
                raise Rejection("invalid_modifier", "modifiers", f"modifier {m!r} is not an object")
            pairs.append((m.get(cfg.modifier_name), m.get(cfg.modifier_price)))
        unit = cfg.price_unit
    else:
        raise Rejection("invalid_modifier", "modifiers", f"modifiers must be text or a list, found {type(v).__name__}")
    out = []
    for name, price in pairs:
        n = clean_text(name)
        if n is None:
            raise Rejection("invalid_modifier", "modifiers", "a modifier has no name")
        try:
            amount = parse_amount(price, unit, "modifier price")
        except Rejection as r:
            raise Rejection("invalid_modifier", "modifiers", f"modifier {n!r}: {r.message}")
        out.append(Modifier(name=n, price=Money(amount=amount, currency=currency)))
    return tuple(out)


def normalize(data: dict[str, Any], cfg: SourceConfig) -> CatalogItem:
    f = cfg.fields
    item_id = parse_id(get_path(data, f.item_id))
    name = clean_text(get_path(data, f.name))
    if name is None:
        raise Rejection("missing_field", "name", "name is missing")
    amount = parse_amount(get_path(data, f.price), cfg.price_unit, "price")
    currency = parse_currency(get_path(data, f.currency) if f.currency else None, cfg)
    category = parse_category(get_path(data, f.category) if f.category else None, cfg)
    available = parse_available(get_path(data, f.available) if f.available else None, cfg)
    modifiers = parse_modifiers(get_path(data, f.modifiers), cfg, currency) if f.modifiers else ()
    try:
        return CatalogItem(source=cfg.name, item_id=item_id, name=name, price=Money(amount=amount, currency=currency),
                           category=category, available=available, modifiers=modifiers)
    except ValidationError as e:
        err = e.errors()[0]
        where = ".".join(str(p) for p in err["loc"]) or None
        raise Rejection("schema", where, f"{where}: {err['msg']}") from e


def mapped_paths(cfg: SourceConfig) -> set[str]:
    return {p for p in cfg.fields.model_dump().values() if p}
