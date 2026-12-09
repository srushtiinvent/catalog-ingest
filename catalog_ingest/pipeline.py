"""One ingestion run per source: fetch -> read -> normalise -> de-duplicate -> guard -> write -> report.

Run statuses:
  ok       the catalog was updated
  blocked  too many rows were rejected (or the feed was empty); the catalog was left unchanged
  failed   the feed couldn't be fetched or read at all; the catalog was left unchanged
"""
from __future__ import annotations

import csv
import json
import logging
import secrets
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import Config, SourceConfig
from .fetch import FetchError, fetch_text
from .logs import log
from .normalize import Rejection, clean_text, mapped_paths, normalize, parse_id
from .readers import RawRecord, SourceFormatError, get_path, leaf_paths, read_records
from .schema import CatalogItem
from .store import RejectedRow, RunRecord, Store

logger = logging.getLogger("catalog_ingest.pipeline")


@dataclass
class Batch:
    """The result of normalising one feed, before anything is written."""

    items: list[CatalogItem] = field(default_factory=list)
    rejected: list[RejectedRow] = field(default_factory=list)
    unmapped: Counter = field(default_factory=Counter)
    rows_read: int = 0


@dataclass
class RunResult:
    run: RunRecord
    rejected: list[RejectedRow]
    report_path: Path | None = None

    @property
    def ok(self) -> bool:
        return self.run.status == "ok"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def _item_id_or_none(data: dict[str, Any] | None, src: SourceConfig) -> str | None:
    if not data:
        return None
    try:
        return parse_id(get_path(data, src.fields.item_id))
    except Rejection:
        return None


def row_label(src: SourceConfig, raw: Any) -> str | None:
    """A human name for a rejected row: its item name, or its id when the name is missing."""
    if not isinstance(raw, dict):
        return None
    for path in (src.fields.name, src.fields.item_id):
        v = get_path(raw, path)
        if isinstance(v, float) and v.is_integer():
            v = int(v)
        text = clean_text(v)
        if text:
            return text[:80]
    return None


def process(records: list[RawRecord], src: SourceConfig) -> Batch:
    batch = Batch(rows_read=len(records))
    first_seen: dict[str, tuple[str, str]] = {}   # item_id -> (location, content hash)
    mapped = mapped_paths(src)
    for rec in records:
        if rec.error:
            batch.rejected.append(RejectedRow(rec.location, "malformed_row", None, rec.error, rec.data))
            continue
        batch.unmapped.update(p for p in leaf_paths(rec.data) if p not in mapped)
        try:
            item = normalize(rec.data, src)
        except Rejection as r:
            batch.rejected.append(RejectedRow(rec.location, r.code, r.field, r.message, rec.data,
                                              _item_id_or_none(rec.data, src)))
            continue
        h = item.content_hash()
        if item.item_id in first_seen:
            where, first_hash = first_seen[item.item_id]
            if first_hash == h:
                row = RejectedRow(rec.location, "duplicate", "item_id",
                                  f"exact repeat of item {item.item_id} at {where}; dropped", rec.data, item.item_id)
            else:
                row = RejectedRow(rec.location, "duplicate_conflict", "item_id",
                                  f"item {item.item_id} already appeared at {where} with different details; "
                                  f"kept the first, ask the partner which is correct", rec.data, item.item_id)
            batch.rejected.append(row)
            continue
        first_seen[item.item_id] = (rec.location, h)
        batch.items.append(item)
    return batch


def guard(batch: Batch, src: SourceConfig) -> str | None:
    """Why this batch must not be written, or None if it's safe to write."""
    if batch.rows_read == 0:
        return "the feed has no records; catalog left unchanged"
    ratio = len(batch.rejected) / batch.rows_read
    if ratio > src.max_reject_ratio:
        return f"{ratio:.0%} of rows were rejected (limit {src.max_reject_ratio:.0%}); catalog left unchanged"
    return None


def keep_ids(batch: Batch) -> set[str]:
    """Items rejected this run keep their last good version instead of being removed."""
    return {r.item_id for r in batch.rejected if r.item_id}


def write_report(path: Path, run: RunRecord, rejected: list[RejectedRow]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["source", "run_id", "location", "code", "field", "message", "raw"])
        for r in rejected:
            w.writerow([run.source, run.run_id, r.location, r.code, r.field or "", r.message,
                        json.dumps(r.raw, ensure_ascii=False, default=str)])


def ingest(src: SourceConfig, config: Config, store: Store, *, client=None, sleep=time.sleep) -> RunResult:
    started, t0 = _now(), time.perf_counter()
    run_id = f"{src.name}-{started.replace(':', '').replace('-', '')}-{secrets.token_hex(2)}"
    log(logger, logging.INFO, "run_started", source=src.name, run_id=run_id, location=src.location)
    metrics: dict[str, Any] = {"rows_read": 0, "accepted": 0, "rejected": 0}
    status, error, batch = "ok", None, Batch()
    try:
        text = fetch_text(src.location, base_dir=config.base_dir, timeout_s=src.timeout_s, retries=src.retries,
                          client=client, sleep=sleep, source=src.name)
        batch = process(read_records(text, src), src)
    except (FetchError, SourceFormatError) as e:
        status, error = "failed", str(e)
    except Exception as e:  # a bug, not bad data: still record the run so it shows up on /status
        logger.exception("unexpected error", extra={"fields": {"source": src.name, "run_id": run_id}})
        status, error = "failed", f"internal error: {type(e).__name__}: {e}"

    metrics.update(rows_read=batch.rows_read, accepted=len(batch.items), rejected=len(batch.rejected),
                   rejected_by_code=dict(Counter(r.code for r in batch.rejected)),
                   unmapped_fields=dict(batch.unmapped.most_common()))
    metrics["reject_ratio"] = round(len(batch.rejected) / batch.rows_read if batch.rows_read else 0.0, 3)
    if status == "ok":
        error = guard(batch, src)
        if error:
            status = "blocked"
        else:
            metrics.update(vars(store.apply(src.name, run_id, batch.items, keep_ids(batch))))

    metrics["duration_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    run = RunRecord(run_id, src.name, started, _now(), status, error, metrics)
    store.record_run(run, batch.rejected)
    report = None
    if batch.rejected:
        report = config.path(config.settings.report_dir) / f"{run_id}.csv"
        write_report(report, run, batch.rejected)
    level = logging.INFO if status == "ok" else logging.ERROR
    log(logger, level, "run_finished", source=src.name, run_id=run_id, status=status, error=error,
        report=str(report) if report else None,
        **{k: v for k, v in metrics.items() if k not in ("unmapped_fields", "rejected_by_code")})
    return RunResult(run, batch.rejected, report)


def ingest_all(config: Config, store: Store, only: str | None = None, **kw) -> list[RunResult]:
    sources = [config.source(only)] if only else config.sources
    return [ingest(s, config, store, **kw) for s in sources]


def check_record(src: SourceConfig, data: dict[str, Any]) -> dict[str, Any]:
    """Normalise one record without storing it (used by the website's "try to break it")."""
    try:
        item = normalize(data, src)
    except Rejection as r:
        return {"ok": False, "code": r.code, "field": r.field, "message": r.message}
    return {"ok": True, "item": item.model_dump(mode="json")}
