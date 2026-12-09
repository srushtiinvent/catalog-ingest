"""Status API (and the website, when web/dist exists).

    GET  /api/health                      is the service up and the database reachable
    GET  /api/status                      last run, last success and health of every source
    GET  /api/sources/{name}/rejections   rejected rows of the last run, with location and reason
    GET  /api/sources/{name}/items        the current catalog for a source
    GET  /api/sources/{name}/feed         the start of the raw feed (for the website)
    POST /api/run                         re-run the demo feeds (rate-limited)
    POST /api/check                       normalise one record without storing it
    GET  /api/sources/{name}/sandbox      a partner's feed as an editable table
    POST /api/sandbox                     ingest an edited copy into a throwaway catalog and report the changes
"""
from __future__ import annotations

import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from . import logs
from .config import load_config
from . import sandbox
from .pipeline import check_record, ingest_all, row_label
from .store import Store, as_dict

WEB_DIST = Path(__file__).resolve().parents[1] / "web" / "dist"


class CheckRequest(BaseModel):
    source: str
    record: dict[str, Any] = Field(max_length=40)

    @field_validator("record")
    @classmethod
    def small_values(cls, v: dict[str, Any]) -> dict[str, Any]:
        for k, val in v.items():
            if len(str(k)) > 100 or len(str(val)) > 1000:
                raise ValueError("record fields must be short")
        return v


Row = dict[str, str]


class SandboxRequest(BaseModel):
    """A visitor's edited copy of one partner's feed. `previous` is the copy they sent last time
    (None the first time, meaning the partner's real feed)."""

    source: str
    rows: list[Row] = Field(max_length=100)
    previous: list[Row] | None = Field(default=None, max_length=100)

    @field_validator("rows", "previous")
    @classmethod
    def small_cells(cls, v: list[Row] | None) -> list[Row] | None:
        for row in v or []:
            if len(row) > 20 or any(len(k) > 100 or len(val) > 300 for k, val in row.items()):
                raise ValueError("rows must be short")
        return v


def _client_ip(request: Request) -> str:
    # Behind a proxy (Render) the last X-Forwarded-For entry is the one the proxy added.
    fwd = request.headers.get("x-forwarded-for")
    return fwd.split(",")[-1].strip() if fwd else (request.client.host if request.client else "?")


def create_app(config_path: str | None = None) -> FastAPI:
    config = load_config(config_path or os.environ.get("CATALOG_CONFIG", "sources.toml"))
    store = Store(config.path(config.settings.db_path))
    hits: dict[tuple[str, str], deque] = defaultdict(deque)

    def rate_limit(request: Request, per_minute: int, bucket: str = "run") -> None:
        now, q = time.monotonic(), hits[(bucket, _client_ip(request))]
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) >= per_minute:
            raise HTTPException(429, "Too many runs. Try again in a minute.")
        q.append(now)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        logs.setup()
        if os.environ.get("CATALOG_RUN_ON_START", "1") == "1" and all(store.last_run(s.name) is None for s in config.sources):
            ingest_all(config, store)  # a fresh deploy shows real results straight away
        yield

    app = FastAPI(title="catalog-ingest", lifespan=lifespan)

    def source_or_404(name: str):
        try:
            return config.source(name)
        except KeyError:
            raise HTTPException(404, f"unknown source: {name}")

    @app.api_route("/api/health", methods=["GET", "HEAD"])
    def health():
        try:
            store.ping()
        except Exception as e:
            return JSONResponse({"ok": False, "db": f"error: {type(e).__name__}"}, status_code=503)
        return {"ok": True, "db": "ok"}

    @app.get("/api/status")
    def status():
        now = datetime.now(timezone.utc)
        stale_after = timedelta(hours=config.settings.stale_after_hours)
        out = []
        for s in config.sources:
            last, good = store.last_run(s.name), store.last_run(s.name, "ok")
            stale = good is None or now - datetime.fromisoformat(good.finished_at.replace("Z", "+00:00")) > stale_after
            out.append({
                "name": s.name, "format": s.format, "categories": s.categories,
                "healthy": bool(last and last.status == "ok" and not stale),
                "stale": stale,
                "last_run": as_dict(last) if last else None,
                "last_success_at": good.finished_at if good else None,
                "items": len(store.items(s.name)),
            })
        return {"ok": all(x["healthy"] for x in out), "sources": out}

    @app.get("/api/sources/{name}/rejections")
    def rejections(name: str, limit: int = 100):
        src = source_or_404(name)
        last = store.last_run(name)
        if last is None:
            return {"run_id": None, "rejections": []}
        rows = store.rejections(last.run_id, min(max(limit, 1), 500))
        return {"run_id": last.run_id, "rejections": [{**r, "label": row_label(src, r["raw"])} for r in rows]}

    @app.get("/api/sources/{name}/items")
    def items(name: str):
        source_or_404(name)
        return {"items": store.items(name)}

    @app.get("/api/sources/{name}/feed")
    def feed(name: str, lines: int = 40):
        src = source_or_404(name)
        if src.location.startswith(("http://", "https://")):
            return {"format": src.format, "text": None}
        path = config.path(src.location)
        try:
            text = path.read_text(encoding="utf-8-sig")
        except OSError:
            return {"format": src.format, "text": None}
        return {"format": src.format, "text": "\n".join(text.splitlines()[: min(max(lines, 1), 200)])}

    @app.post("/api/run")
    def run(request: Request):
        rate_limit(request, 6)
        results = ingest_all(config, store)
        return {"runs": [as_dict(r.run) for r in results]}

    @app.post("/api/check")
    def check(req: CheckRequest):
        return check_record(source_or_404(req.source), req.record)

    @app.get("/api/sources/{name}/sandbox")
    def sandbox_start(name: str):
        src = source_or_404(name)
        return {"columns": sandbox.columns(src), "rows": sandbox.starting_rows(src, config)}

    @app.post("/api/sandbox")
    def sandbox_run(req: SandboxRequest, request: Request):
        rate_limit(request, 30, "sandbox")
        src = source_or_404(req.source)
        previous = req.previous if req.previous is not None else sandbox.starting_rows(src, config)
        return sandbox.run(src, previous, req.rows)

    if WEB_DIST.exists():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.api_route("/{path:path}", methods=["GET", "HEAD"])
        def spa(path: str):
            f = (WEB_DIST / path).resolve()
            inside = WEB_DIST.resolve() in f.parents
            return FileResponse(f if path and inside and f.is_file() else WEB_DIST / "index.html")

    return app


app = create_app() if os.environ.get("CATALOG_NO_APP") != "1" else None
