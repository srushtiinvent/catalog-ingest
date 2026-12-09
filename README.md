# Catalog Kitchen

[![tests](https://github.com/srushtiinvent/catalog-kitchen/actions/workflows/ci.yml/badge.svg)](https://github.com/srushtiinvent/catalog-kitchen/actions/workflows/ci.yml)

Ingests catalog feeds from partners (a restaurant's CSV, a supermarket's JSON, a pharmacy's XML), each with its own
field names and its own mistakes, into **one validated catalog**. Every rejected row is reported with its location
and the reason. Re-running never creates duplicates, and a badly broken feed is blocked instead of damaging the catalog.

It comes with a small website, **Catalog Kitchen**, that runs the real pipeline and shows the result to people who
don't read logs.

![Catalog Kitchen: three partner feeds, a run button, and each feed sorted into accepted and rejected rows](docs/img/catalog-kitchen.png)

> The three partners and all their data are made up. The fixture files are deliberately messy so that every
> rejection path is exercised. No real partner data was used.

## What it does

| Step | What happens | Code |
|---|---|---|
| Fetch | Local file or HTTP(S). HTTP gets a timeout per attempt and retries with exponential backoff on timeouts, connection errors, 429 and 5xx (`Retry-After` honoured, capped at 30 s). Other 4xx fail at once. | `catalog_ingest/fetch.py` |
| Read | CSV, JSON (nested, `records_path`) or XML (attributes as `@name`). Each record keeps its location: `line 7`, `data.products[3]`, `<item> #5`. A broken row becomes a rejection; a broken file fails the source. XML with a DOCTYPE is refused. | `catalog_ingest/readers.py` |
| Normalise | Partner field names are mapped in `sources.toml`. Prices like `₹ 249.00`, `Rs. 279`, `1,099` or `27500` paise become decimals. Availability words (`Y`, `IN_STOCK`, `discontinued`, partner-specific ones) become booleans. Modifiers come from `name:price` text or JSON lists. | `catalog_ingest/normalize.py` |
| Validate | Pydantic model: id, name, price > 0 with at most 2 decimals and an ISO currency matching the source, a category from the source's allowed list, availability, modifiers in the same currency. | `catalog_ingest/schema.py` |
| De-duplicate | A repeated item id in one feed is rejected: `duplicate` if identical, `duplicate_conflict` if the details differ (the first one is kept). | `catalog_ingest/pipeline.py` |
| Guard | If the feed is empty, or more rows are rejected than the source allows (`max_reject_ratio`, default 50%), the run is **blocked** and nothing is written. | `catalog_ingest/pipeline.py` |
| Write | SQLite, keyed by (source, item id) with a content hash: unchanged items aren't rewritten, so re-runs are idempotent. One run is one transaction. Items missing from a feed are marked removed, not deleted. Items rejected this run keep their last good version. | `catalog_ingest/store.py` |
| Report | Rejected rows go to `reports/<run_id>.csv` (location, code, field, message, raw row) and the database. Each run records metrics and counts partner fields that didn't map to the catalog. | `catalog_ingest/pipeline.py` |
| Sandbox | "Be the partner" on the website: a visitor edits a partner's feed as a table and sends it. The same `process`, guard and `Store.apply` run against a throwaway SQLite file, and the reply lists what was inserted, updated (field by field), removed and held back. Nothing is stored between requests, so visitors can't change the shared catalog or see each other's edits. | `catalog_ingest/sandbox.py` |
| Observe | One JSON log line per event. `/api/health` and `/api/status` (last run, last success, stale flag per source). The CLI exits 1 if any source is not ok. | `catalog_ingest/logs.py`, `catalog_ingest/api.py` |

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python -m catalog_ingest run                     # ingest all sources
python -m catalog_ingest run --source freshmart  # just one
python -m catalog_ingest status                  # last run of each source
pytest -q                                        # tests
```

Output of the first run on the fixtures:

```
spice_route  ok       read=25 accepted=14 rejected=11 inserted=14 updated=0 unchanged=0 removed=0
freshmart    ok       read=16 accepted=10 rejected=6 inserted=10 updated=0 unchanged=0 removed=0
wellcare     ok       read=15 accepted=9 rejected=6 inserted=9 updated=0 unchanged=0 removed=0
```

Running it again gives `inserted=0 ... unchanged=14` (and 10, 9): nothing is duplicated.

**Website:** `cd web && npm install && npm run build`, then `python -m catalog_ingest serve` and open
http://127.0.0.1:8000. For frontend work, run `npm run dev` in `web/` (it proxies `/api` to :8000).

**Deploy:** the `Dockerfile` builds the website and the app into one image that listens on `$PORT` (Render, Fly.io…).
A fresh deploy ingests the fixtures on start so the page has data straight away.

## Adding a partner

Add a block to `sources.toml`. No code changes are needed if the feed is CSV, JSON or XML:

```toml
[sources.freshmart]
format = "json"
location = "fixtures/freshmart_catalog.json"   # or https://partner.example/feed.json
records_path = "data.products"                 # where the list of items is
currency = "INR"                               # default and expected currency
price_unit = "minor"                           # prices arrive in paise
categories = ["Fruits", "Dairy", "Bakery"]     # optional; any other category is rejected
[sources.freshmart.availability]
LOW_STOCK = true                               # this partner's own stock word
[sources.freshmart.fields]
item_id = "productId"
name = "title"
price = "price.amount_minor"
currency = "price.currency"
category = "dept.l1"
available = "stock_status"
modifiers = "options"
```

Unknown keys in the config are errors, so a typo fails loudly instead of being ignored.

`categories` matches ignoring case and spacing ("main  COURSE" becomes "Main Course") and stores the list's spelling.
A category not on the list is rejected as `unknown_category`, so a typo like "Main c" can't create a new menu section.
A missing category is stored as `uncategorized`. Leave `categories` out to accept any text.

## API

| Endpoint | What it returns |
|---|---|
| `GET /api/health` (also `HEAD`) | `{"ok": true, "db": "ok"}`, or 503 if the database can't be read |
| `GET /api/status` | per source: allowed categories, last run (status, error, metrics), last success time, `stale`, `healthy`, item count; plus an overall `ok` |
| `GET /api/sources/{name}/rejections?limit=100` | rejected rows of the last run, each with a `label` (the item name, or its id when the name is missing) |
| `GET /api/sources/{name}/items` | the current catalog for that source |
| `POST /api/run` | re-runs every source (6 per minute per IP; used by the website) |
| `POST /api/check` | normalises one record without storing it (used by "Try to break it") |
| `GET /api/sources/{name}/sandbox` | the partner's feed as table rows, one column per mapped field |
| `POST /api/sandbox` | `{source, rows, previous}`: ingests `rows` into a throwaway catalog built from `previous` (the partner's real feed if omitted) and returns inserted, updated, removed and rejected rows. At most 100 rows; 30 requests a minute per visitor |

A source is **healthy** when its last run was `ok` and its last success is newer than `stale_after_hours` (24 by default).

## Runbook: a source is failing

**1. Find out what state it's in.**

```bash
python -m catalog_ingest status          # or: curl -s https://<host>/api/status | jq '.sources[] | {name, healthy, stale, last_run: .last_run | {status, error}}'
```

**2. Match the status and error to a cause.**

| Status | Error looks like | Most likely cause | What to do |
|---|---|---|---|
| `failed` | `file not found` / `HTTP 404 from partner (not retried)` | the feed moved | confirm the new location with the partner, update `location` |
| `failed` | `HTTP 401` / `HTTP 403 (not retried)` | access revoked or expired | contact the partner (this tool doesn't send credentials yet) |
| `failed` | `gave up after 4 attempts: timed out` / `HTTP 503` | partner outage | nothing was written; re-run later. If it's still failing when the source goes stale, escalate to the partner |
| `failed` | `invalid JSON at line 812 column 4` / `XML is not well-formed at line 40 column 7` | the partner sent a truncated or broken file | open the file at that line, send the excerpt to the partner |
| `failed` | `internal error: ...` | a bug here | the log line has the traceback; save the feed as a test fixture and fix |
| `blocked` | `100% of rows were rejected (limit 50%)` | usually the partner changed its format | see the example below |
| `blocked` | `the feed has no records` | empty export, or `records_path` is wrong | check the file; ask the partner whether the catalog is really empty |
| `ok`, `stale: true` | | the scheduler (cron, CI) isn't running | check the job that calls `python -m catalog_ingest run` |
| `ok`, rejections rising | | data quality is slipping | open the rejection report and group by `code`; send the rows to the partner |
| `ok`, many `unknown_category` | `category 'Snacks & Namkeen' is not one of ...` | the partner added or renamed a menu section | if it's a real section, add it to that source's `categories` and re-run; if it's a typo, send the rows back |

**3. Read the logs for that source.** Every line is JSON:

```bash
python -m catalog_ingest run --source wellcare 2> run.log
jq 'select(.source == "wellcare")' run.log
```

**4. Fix, then re-run just that source.** Re-running is always safe: unchanged items aren't rewritten and nothing is duplicated.

```bash
python -m catalog_ingest run --source wellcare && echo fixed
```

**5. Write it up:** what failed, the cause, the fix, and anything the partner needs to change. Attach the rejection report.

### Worked example: a partner renames a field

The pharmacy starts sending `<price>` instead of `<mrp>`. Real output from this repository, report path shortened
(the same case is covered by `test_too_many_rejections_blocks_the_run_and_keeps_the_catalog`):

```
wellcare     blocked  read=15 accepted=0 rejected=15  (100% of rows were rejected (limit 50%); catalog left unchanged)
             rejection report: reports/wellcare-20261209T140436Z-91b1.csv
```

The run's metrics point straight at the cause: every rejection is `missing_field` (price), and a new unmapped
field appeared, `price`, on all 15 rows:

```
rejected_by_code: {'missing_field': 15}
unmapped_fields:  {'price': 15, 'rx_required': 6, 'discount_price': 1, 'storage': 1, 'age_restricted': 1}
```

The guard kept the 9 existing pharmacy items online. The fix is one line in `sources.toml` (`price = "price"`), and
the re-run is `ok` with `unchanged=9`: the catalog was never touched.

## Catalog model gaps

Fields partners send that the catalog has no place for are counted on every run. What they are and what I'd change:
[docs/catalog-model-gaps.md](docs/catalog-model-gaps.md).

## Tests

`pytest -q` runs 84 tests: price, availability, currency, category and modifier parsing; CSV, JSON and XML readers including
malformed rows and broken files; idempotent re-runs, updates, removals, the reject guard and rollback; the sandbox's insert/update/remove/reject report; HTTP retries,
backoff, `Retry-After` and non-retried 4xx (with a mocked partner server); and the API. CI runs them on Python 3.11
and 3.12, ingests the fixtures, and builds the website.

## Limitations

- **SQLite, one process.** Fine for a demo and for a few partners. Several workers would need Postgres and a lock per source.
- **No scheduler built in.** Runs are triggered by the CLI (cron, CI) or the website. `stale` on `/api/status` shows when runs stop.
- **No partner authentication** for HTTP sources yet (no API keys or OAuth).
- **Whole-file reads.** Feeds are capped at 20 MB and read into memory; very large feeds would need streaming.
- **Fixed availability and price rules.** A new partner word like `BACKORDER` is rejected until it's added to that source's `availability` map. That's deliberate (no guessing), but it means config changes for new partners.
- **On a free host, the demo database resets** when the service restarts; it re-ingests the fixtures on start.

## Layout

```
catalog_ingest/   schema, config, readers, normalize, store, fetch, pipeline, sandbox, logs, api, CLI (__main__)
fixtures/         the three messy partner feeds
sources.toml      partner field mappings and settings
tests/            pytest suite
web/              Catalog Kitchen website (React + Vite)
docs/             catalog model gaps, screenshot
```
