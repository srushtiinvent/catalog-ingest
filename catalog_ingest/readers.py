"""Turn a partner feed (CSV, JSON or XML text) into raw records with a source location.

Readers don't interpret values: they only split the feed into records. A broken row
becomes a RawRecord with an error (so it lands in the rejection report), while a broken
file raises SourceFormatError (so the whole run is marked failed).
"""
from __future__ import annotations

import csv
import io
import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Any, Iterator

from .config import SourceConfig


class SourceFormatError(Exception):
    """The feed as a whole can't be read (invalid JSON/XML, missing records list...)."""


@dataclass
class RawRecord:
    location: str               # where it came from, e.g. "line 7" or "data.products[3]"
    data: dict[str, Any] | None
    error: str | None = None    # set when the record itself is malformed


def get_path(data: dict[str, Any], path: str) -> Any:
    """data["a.b"] if that key exists (flat CSV/XML), else walk nested dicts: data["a"]["b"]."""
    if path in data:
        return data[path]
    cur: Any = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def leaf_paths(data: dict[str, Any], prefix: str = "") -> set[str]:
    """All field paths in a record; lists count as one field. Used to find unmapped fields."""
    out: set[str] = set()
    for k, v in data.items():
        p = f"{prefix}{k}"
        if isinstance(v, dict) and v:
            out |= leaf_paths(v, p + ".")
        else:
            out.add(p)
    return out


def read_csv(text: str, cfg: SourceConfig) -> Iterator[RawRecord]:
    reader = csv.DictReader(io.StringIO(text), restkey="__extra__", restval=None)
    header = reader.fieldnames or []
    if not header:
        raise SourceFormatError("CSV has no header row")
    for row in reader:
        loc = f"line {reader.line_num}"
        extra = row.pop("__extra__", [])
        values = [v for v in row.values() if v is not None] + list(extra)
        if not any(v.strip() for v in values):
            continue  # blank or whitespace-only line
        if len(values) != len(header):
            # Keep what the row did contain, so the report can still say which item it was.
            partial = {k: v for k, v in row.items() if v is not None}
            yield RawRecord(loc, partial, f"row has {len(values)} fields, header has {len(header)}")
            continue
        yield RawRecord(loc, dict(row))


def read_json(text: str, cfg: SourceConfig) -> Iterator[RawRecord]:
    try:
        doc = json.loads(text)
    except json.JSONDecodeError as e:
        raise SourceFormatError(f"invalid JSON at line {e.lineno} column {e.colno}: {e.msg}") from e
    path = cfg.records_path or ""
    items = get_path(doc, path) if path else doc
    if not isinstance(items, list):
        raise SourceFormatError(f"expected a list of items at {path or 'the top level'!r}, found {type(items).__name__}")
    for i, item in enumerate(items):
        loc = f"{path}[{i}]" if path else f"[{i}]"
        if isinstance(item, dict):
            yield RawRecord(loc, item)
        else:
            yield RawRecord(loc, None, f"expected an object, found {type(item).__name__}")


def _flatten_element(el: ET.Element) -> dict[str, Any]:
    """<item sku="1"><name>Tea</name><mrp currency="INR">10</mrp></item>
    -> {"@sku": "1", "name": "Tea", "mrp": "10", "mrp@currency": "INR"}"""
    out: dict[str, Any] = {f"@{k}": v for k, v in el.attrib.items()}
    for child in el:
        out[child.tag] = (child.text or "").strip() if len(child) == 0 else [_flatten_element(c) for c in child]
        for k, v in child.attrib.items():
            out[f"{child.tag}@{k}"] = v
    return out


def read_xml(text: str, cfg: SourceConfig) -> Iterator[RawRecord]:
    if "<!DOCTYPE" in text[:2000].upper():
        # Partner feeds never need a DTD, and refusing them rules out entity-expansion attacks.
        raise SourceFormatError("XML with a DOCTYPE is not accepted")
    try:
        root = ET.fromstring(text)
    except ET.ParseError as e:
        line, col = e.position
        raise SourceFormatError(f"XML is not well-formed at line {line} column {col}") from e
    tag = cfg.records_path or "item"
    for i, el in enumerate(root.iter(tag)):
        yield RawRecord(f"<{tag}> #{i + 1}", _flatten_element(el))


READERS = {"csv": read_csv, "json": read_json, "xml": read_xml}


def read_records(text: str, cfg: SourceConfig) -> list[RawRecord]:
    return list(READERS[cfg.format](text, cfg))
