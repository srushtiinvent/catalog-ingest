"""Per-partner settings, loaded from a TOML file.

Each partner names its fields differently, so the mapping from partner field to catalog
field lives in config, not code. Adding a partner with a new layout should only need
a new [sources.<name>] block.
"""
from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class FieldMap(BaseModel):
    """Partner field names. Nested JSON uses dots ("price.amount_minor"); XML attributes use "@name"."""

    model_config = ConfigDict(extra="forbid")

    item_id: str
    name: str
    price: str
    currency: str | None = None      # per-record currency field; otherwise the source's currency is used
    category: str | None = None
    available: str | None = None
    modifiers: str | None = None


class SourceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    format: Literal["csv", "json", "xml"]
    location: str                    # file path (relative to the config file) or http(s) URL
    fields: FieldMap
    currency: str | None = None      # default and expected currency for this partner
    price_unit: Literal["major", "minor"] = "major"   # "minor" = paise/cents as integers
    records_path: str | None = None  # JSON: dotted path to the list of items; XML: the item tag
    availability: dict[str, bool] = Field(default_factory=dict)  # partner-specific status words
    default_available: bool | None = None  # used only when the feed has no availability value
    categories: list[str] | None = None    # allowed categories; None accepts any text
    modifier_name: str = "name"      # keys inside JSON modifier objects
    modifier_price: str = "price"
    max_reject_ratio: float = Field(default=0.5, ge=0, le=1)  # above this, the run is blocked
    timeout_s: float = Field(default=15, gt=0)
    retries: int = Field(default=3, ge=0, le=10)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    db_path: str = "catalog.db"
    report_dir: str = "reports"
    stale_after_hours: float = 24


class Config(BaseModel):
    settings: Settings
    sources: list[SourceConfig]
    base_dir: Path

    def source(self, name: str) -> SourceConfig:
        for s in self.sources:
            if s.name == name:
                return s
        raise KeyError(name)

    def path(self, p: str) -> Path:
        q = Path(p)
        return q if q.is_absolute() else self.base_dir / q


def load_config(path: str | Path) -> Config:
    path = Path(path)
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    sources = [SourceConfig(name=name, **body) for name, body in raw.get("sources", {}).items()]
    return Config(settings=Settings(**raw.get("settings", {})), sources=sources, base_dir=path.resolve().parent)
