import json
import logging

import httpx
import pytest

from catalog_ingest.fetch import FetchError, fetch_text
from catalog_ingest.logs import JsonFormatter, log

URL = "https://partner.example/feed.json"


def client_with(*answers):
    """A fake partner server that replies with each answer in turn (a status code or an exception)."""
    calls = []

    def handler(request):
        calls.append(request)
        a = answers[min(len(calls) - 1, len(answers) - 1)]
        if isinstance(a, Exception):
            raise a
        status, body, headers = a if isinstance(a, tuple) else (a, "{}", {})
        return httpx.Response(status, text=body, headers=headers)

    return httpx.Client(transport=httpx.MockTransport(handler)), calls


def test_retries_temporary_errors_then_succeeds(tmp_path):
    client, calls = client_with(503, httpx.ConnectTimeout("slow"), (200, '{"ok": 1}', {}))
    waits = []
    assert fetch_text(URL, base_dir=tmp_path, client=client, sleep=waits.append) == '{"ok": 1}'
    assert len(calls) == 3 and waits == [0.5, 1.0]


def test_honours_retry_after(tmp_path):
    client, _ = client_with((429, "", {"Retry-After": "7"}), (200, "x", {}))
    waits = []
    fetch_text(URL, base_dir=tmp_path, client=client, sleep=waits.append)
    assert waits == [7.0]


def test_client_errors_are_not_retried(tmp_path):
    client, calls = client_with(404)
    with pytest.raises(FetchError, match="HTTP 404"):
        fetch_text(URL, base_dir=tmp_path, client=client, sleep=lambda s: None)
    assert len(calls) == 1


def test_gives_up_after_the_retry_budget(tmp_path):
    client, calls = client_with(502)
    with pytest.raises(FetchError, match="gave up after 3 attempts: HTTP 502"):
        fetch_text(URL, base_dir=tmp_path, retries=2, client=client, sleep=lambda s: None)
    assert len(calls) == 3


def test_local_files_and_missing_files(tmp_path):
    (tmp_path / "f.csv").write_bytes("﻿a,b\n".encode())
    assert fetch_text("f.csv", base_dir=tmp_path) == "a,b\n"  # byte-order mark removed
    with pytest.raises(FetchError, match="file not found"):
        fetch_text("nope.csv", base_dir=tmp_path)


def test_log_lines_are_json():
    rec = logging.LogRecord("x", logging.INFO, "f", 1, "run_finished", None, None)
    rec.fields = {"source": "freshmart", "accepted": 10}
    body = json.loads(JsonFormatter().format(rec))
    assert body["event"] == "run_finished" and body["source"] == "freshmart" and body["accepted"] == 10
    log(logging.getLogger("t"), logging.INFO, "ok")  # does not raise
