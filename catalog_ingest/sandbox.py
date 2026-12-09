""""Be the partner": run the real pipeline on a visitor's edited copy of a feed, without touching the catalog.

The visitor edits a partner's feed as a table (one column per mapped field) and sends it. Nothing is
stored between requests: each request builds a throwaway catalog from the feed the visitor sent last
time (`previous`), then ingests the new one into it, so the result shows exactly what the change did:
items inserted, updated (with the fields that changed), removed and rejected.
"""
from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .config import Config, SourceConfig
from .fetch import fetch_text
from .pipeline import Batch, guard, keep_ids, process, row_label
from .readers import RawRecord, get_path, read_records
from .store import Store

FIELD_ORDER = ("item_id", "name", "price", "currency", "category", "available", "modifiers")
SHOWN = ("name", "price", "category", "available", "modifiers")   # fields compared for "updated"


def columns(src: SourceConfig) -> list[dict[str, str]]:
    """The partner's own field names for each catalog field it sends, in a fixed order."""
    f = src.fields.model_dump()
    return [{"key": k, "path": f[k]} for k in FIELD_ORDER if f.get(k)]


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, (list, dict)):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def starting_rows(src: SourceConfig, config: Config) -> list[dict[str, str]]:
    """The partner's current feed as table rows. Records that aren't readable as rows are left out."""
    text = fetch_text(src.location, base_dir=config.base_dir, timeout_s=src.timeout_s, retries=src.retries,
                      source=src.name)
    paths = [c["path"] for c in columns(src)]
    return [{p: _cell(get_path(r.data, p)) for p in paths}
            for r in read_records(text, src) if r.error is None and isinstance(r.data, dict)]


def to_records(rows: list[dict[str, str]], src: SourceConfig) -> list[RawRecord]:
    """Table rows back into feed records. Blank rows are skipped; unknown columns are ignored."""
    cols = columns(src)
    out = []
    for i, row in enumerate(rows, start=1):
        data: dict[str, Any] = {}
        for c in cols:
            v = row.get(c["path"], "")
            if v.strip() == "":
                continue
            if c["key"] == "modifiers" and v.lstrip().startswith("["):
                try:
                    v = json.loads(v)       # a JSON partner's option list, as shown in the table
                except ValueError:
                    pass                    # left as text, so it's rejected with a clear reason
            data[c["path"]] = v
        if data:
            out.append(RawRecord(f"row {i}", data))
    return out


def _view(row: dict) -> dict[str, Any]:
    return {"item_id": row["item_id"], "name": row["name"], "price": row["price"], "currency": row["currency"],
            "category": row["category"], "available": bool(row["available"]),
            "modifiers": [m["name"] for m in json.loads(row["modifiers"])]}


def _key(src: SourceConfig, r) -> tuple:
    # Row numbers shift when rows are added or removed, so a rejection is matched by item and reason.
    return (row_label(src, r.raw), r.code, r.field)


def run(src: SourceConfig, previous: list[dict[str, str]], rows: list[dict[str, str]]) -> dict[str, Any]:
    with tempfile.TemporaryDirectory() as d:
        store = Store(Path(d) / "sandbox.db")
        base = process(to_records(previous, src), src)
        if guard(base, src) is None:
            store.apply(src.name, "before", base.items, keep_ids(base))
        before = {r["item_id"]: _view(r) for r in store.items(src.name)}

        batch: Batch = process(to_records(rows, src), src)
        error = guard(batch, src)
        counts = None
        if error is None:
            counts = vars(store.apply(src.name, "after", batch.items, keep_ids(batch)))
        after = {r["item_id"]: _view(r) for r in store.items(src.name)}

    already = {_key(src, r) for r in base.rejected}   # rows that were broken before this edit
    updated = []
    for item_id, new in after.items():
        old = before.get(item_id)
        if old is not None and old != new:
            diffs = [{"field": k, "before": old[k], "after": new[k]} for k in SHOWN if old[k] != new[k]]
            updated.append({**new, "changes": diffs})
    return {
        "status": "blocked" if error else "ok",
        "error": error,
        "rows_read": batch.rows_read,
        "accepted": len(batch.items),
        "counts": counts,
        "inserted": [v for k, v in after.items() if k not in before],
        "updated": updated,
        "removed": [v for k, v in before.items() if k not in after],
        "rejected": [{"location": r.location, "code": r.code, "field": r.field, "message": r.message,
                      "label": row_label(src, r.raw), "new": _key(src, r) not in already}
                     for r in batch.rejected],
    }
