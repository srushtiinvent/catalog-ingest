"""Command line.

    python -m catalog_ingest run                 # ingest every source
    python -m catalog_ingest run --source freshmart
    python -m catalog_ingest status              # last run of each source
    python -m catalog_ingest serve --port 8000   # status API + website

Exit code is 1 if any source ended blocked or failed, so cron / CI can alert on it.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import logs
from .config import load_config
from .pipeline import ingest_all
from .store import Store


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="catalog_ingest")
    p.add_argument("--config", default=os.environ.get("CATALOG_CONFIG", "sources.toml"))
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="ingest sources")
    run.add_argument("--source", help="only this source")
    sub.add_parser("status", help="show the last run of each source")
    serve = sub.add_parser("serve", help="start the status API and website")
    serve.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8000)))
    serve.add_argument("--host", default="127.0.0.1")
    args = p.parse_args(argv)

    logs.setup()
    config = load_config(args.config)
    store = Store(config.path(config.settings.db_path))

    if args.cmd == "run":
        results = ingest_all(config, store, only=args.source)
        for r in results:
            m = r.run.metrics
            line = (f"{r.run.source:<12} {r.run.status:<8} read={m['rows_read']} accepted={m['accepted']} "
                    f"rejected={m['rejected']}")
            if r.run.status == "ok":
                line += f" inserted={m['inserted']} updated={m['updated']} unchanged={m['unchanged']} removed={m['removed']}"
            if r.run.error:
                line += f"  ({r.run.error})"
            if r.report_path:
                line += f"\n{'':<12} rejection report: {r.report_path}"
            print(line)
        return 0 if all(r.ok for r in results) else 1

    if args.cmd == "status":
        out = {s.name: (lambda r: r and {"status": r.status, "finished_at": r.finished_at, "error": r.error,
                                          "rows_read": r.metrics.get("rows_read"), "accepted": r.metrics.get("accepted"),
                                          "rejected": r.metrics.get("rejected")})(store.last_run(s.name))
               for s in config.sources}
        print(json.dumps(out, indent=2))
        return 0

    import uvicorn
    os.environ["CATALOG_CONFIG"] = args.config
    uvicorn.run("catalog_ingest.api:app", host=args.host, port=args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
