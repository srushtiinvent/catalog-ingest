"""SQLite storage: the catalog, run history and rejected rows.

Idempotency comes from the primary key (source, item_id) plus a content hash: re-running
the same feed finds every item unchanged and writes nothing new. One run is one
transaction, so a crash half-way leaves the previous catalog intact.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Iterator

from .schema import CatalogItem

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    source        TEXT NOT NULL,
    item_id       TEXT NOT NULL,
    name          TEXT NOT NULL,
    price         TEXT NOT NULL,          -- decimal as text, never float
    currency      TEXT NOT NULL,
    category      TEXT NOT NULL,
    available     INTEGER NOT NULL,
    modifiers     TEXT NOT NULL,          -- JSON list
    content_hash  TEXT NOT NULL,
    first_run     TEXT NOT NULL,
    last_run      TEXT NOT NULL,
    removed_run   TEXT,                   -- set when the item vanished from a successful run
    PRIMARY KEY (source, item_id)
);
CREATE TABLE IF NOT EXISTS runs (
    run_id       TEXT PRIMARY KEY,
    source       TEXT NOT NULL,
    started_at   TEXT NOT NULL,
    finished_at  TEXT NOT NULL,
    status       TEXT NOT NULL,           -- ok | blocked | failed
    error        TEXT,
    metrics      TEXT NOT NULL            -- JSON: rows_read, accepted, rejected, inserted, ...
);
CREATE INDEX IF NOT EXISTS runs_source_time ON runs (source, started_at);
CREATE TABLE IF NOT EXISTS rejections (
    run_id    TEXT NOT NULL,
    source    TEXT NOT NULL,
    location  TEXT NOT NULL,
    code      TEXT NOT NULL,
    field     TEXT,
    message   TEXT NOT NULL,
    raw       TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS rejections_run ON rejections (run_id);
"""


@dataclass
class WriteCounts:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    removed: int = 0


@dataclass
class RejectedRow:
    location: str
    code: str
    field: str | None
    message: str
    raw: dict | str | None = None
    item_id: str | None = None   # if known, the item keeps its last good version


@dataclass
class RunRecord:
    run_id: str
    source: str
    started_at: str
    finished_at: str
    status: str
    error: str | None
    metrics: dict = field(default_factory=dict)


class Store:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self._conn() as c:
            c.executescript(SCHEMA)

    @contextmanager
    def _conn(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def ping(self) -> bool:
        with self._conn() as c:
            return c.execute("SELECT 1").fetchone()[0] == 1

    def apply(self, source: str, run_id: str, items: list[CatalogItem], keep: set[str]) -> WriteCounts:
        """Upsert this run's items and mark items missing from the feed as removed.

        `keep` lists item ids that were rejected this run: they stay as they were, so a
        bad row never removes a real item from the catalog.
        """
        counts = WriteCounts()
        seen = {i.item_id for i in items}
        with self._conn() as c:
            c.execute("BEGIN IMMEDIATE")
            try:
                old = {r["item_id"]: r for r in c.execute(
                    "SELECT item_id, content_hash, removed_run FROM items WHERE source = ?", (source,))}
                for it in items:
                    h = it.content_hash()
                    row = (it.name, str(it.price.amount), it.price.currency, it.category, int(it.available),
                           json.dumps([m.model_dump(mode="json") for m in it.modifiers]), h)
                    prev = old.get(it.item_id)
                    if prev is None:
                        c.execute("INSERT INTO items (name, price, currency, category, available, modifiers, content_hash,"
                                  " source, item_id, first_run, last_run) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                  (*row, source, it.item_id, run_id, run_id))
                        counts.inserted += 1
                    elif prev["content_hash"] == h and prev["removed_run"] is None:
                        c.execute("UPDATE items SET last_run = ? WHERE source = ? AND item_id = ?", (run_id, source, it.item_id))
                        counts.unchanged += 1
                    else:
                        c.execute("UPDATE items SET name=?, price=?, currency=?, category=?, available=?, modifiers=?,"
                                  " content_hash=?, last_run=?, removed_run=NULL WHERE source=? AND item_id=?",
                                  (*row, run_id, source, it.item_id))
                        counts.updated += 1
                for item_id, prev in old.items():
                    if item_id not in seen and item_id not in keep and prev["removed_run"] is None:
                        c.execute("UPDATE items SET removed_run = ? WHERE source = ? AND item_id = ?", (run_id, source, item_id))
                        counts.removed += 1
                c.execute("COMMIT")
            except Exception:
                c.execute("ROLLBACK")
                raise
        return counts

    def record_run(self, run: RunRecord, rejected: list[RejectedRow]) -> None:
        with self._conn() as c:
            c.execute("BEGIN")
            c.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?)",
                      (run.run_id, run.source, run.started_at, run.finished_at, run.status, run.error, json.dumps(run.metrics)))
            c.executemany("INSERT INTO rejections VALUES (?,?,?,?,?,?,?)",
                          [(run.run_id, run.source, r.location, r.code, r.field, r.message, json.dumps(r.raw, default=str))
                           for r in rejected])
            c.execute("COMMIT")

    def items(self, source: str, include_removed: bool = False) -> list[dict]:
        q = "SELECT * FROM items WHERE source = ?" + ("" if include_removed else " AND removed_run IS NULL")
        with self._conn() as c:
            return [dict(r) for r in c.execute(q + " ORDER BY item_id", (source,))]

    def last_run(self, source: str, status: str | None = None) -> RunRecord | None:
        q, args = "SELECT * FROM runs WHERE source = ?", [source]
        if status:
            q += " AND status = ?"
            args.append(status)
        with self._conn() as c:
            r = c.execute(q + " ORDER BY started_at DESC, rowid DESC LIMIT 1", args).fetchone()
        return None if r is None else RunRecord(**{**dict(r), "metrics": json.loads(r["metrics"])})

    def rejections(self, run_id: str, limit: int = 100) -> list[dict]:
        with self._conn() as c:
            rows = c.execute("SELECT location, code, field, message, raw FROM rejections WHERE run_id = ?"
                             " ORDER BY rowid LIMIT ?", (run_id, limit)).fetchall()
        return [{**dict(r), "raw": json.loads(r["raw"])} for r in rows]


def as_dict(run: RunRecord) -> dict:
    return asdict(run)
