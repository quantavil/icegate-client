#!/usr/bin/env python3
"""Fill icegate-run.py's code history from the IRN/DRN tables you have mailed.

    uv run python scripts/learn-codes.py

Reads your sent mail through the `gws` CLI (read-only) and writes <state-dir>/code-history.json.
Only sent mail counts, so a table someone mails to you cannot steer the suggestions. Run it once per
machine; running it again is harmless (each count becomes the larger of the old and the mailed one).
"""

from __future__ import annotations

import base64
import importlib.util
import json
import re
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Iterator

from lxml import html

QUERY = '"Find below the IRN and DRN details" in:sent'

spec = importlib.util.spec_from_file_location("icegate_run", Path(__file__).resolve().with_name("icegate-run.py"))
run = importlib.util.module_from_spec(spec)
sys.modules["icegate_run"] = run
spec.loader.exec_module(run)


def gws(method: str, params: dict) -> dict:
    argv = ["gws", "gmail", "users", "messages", method, "--params", json.dumps(params)]
    for _ in range(3):
        done = subprocess.run(argv, capture_output=True, text=True)
        if done.returncode == 0:
            return json.loads(done.stdout)
    raise SystemExit(f"gws {method} failed (exit {done.returncode}); check `gws auth status`")


def message_ids() -> Iterator[str]:
    params = {"userId": "me", "q": QUERY, "maxResults": 500}
    while True:
        page = gws("list", params)
        yield from (m["id"] for m in page.get("messages", []))
        if not page.get("nextPageToken"):
            return
        params["pageToken"] = page["nextPageToken"]


def html_bodies(part: dict) -> Iterator[str]:
    data = part.get("body", {}).get("data")
    if part.get("mimeType") == "text/html" and data:
        yield base64.urlsafe_b64decode(data + "===").decode("utf-8", "replace")
    for child in part.get("parts", []):
        yield from html_bodies(child)


def table_rows(body: str) -> Iterator[tuple[str, str, str]]:
    """(IRN, file name, code) from every IRN/DRN table in one mail body."""
    for table in html.fromstring(body).xpath("//table"):
        rows = [[" ".join(c.text_content().split()) for c in tr.xpath("./td|./th")] for tr in table.xpath(".//tr")]
        head = [h.lower() for h in rows[0]] if rows else []
        if not {"file name", "irn", "document type"} <= set(head):
            continue
        for cells in rows[1:]:
            if len(cells) != len(head):
                continue
            row = dict(zip(head, cells))
            code = row["document type"].split("-", 1)[0].strip().upper()
            if re.fullmatch(r"[0-9]{16}", row["irn"]) and re.fullmatch(r"[A-Z0-9]{5,6}", code):
                yield row["irn"], row["file name"], code


def mailed(message_id: str) -> list[tuple[str, str, str]]:
    message = gws("get", {"userId": "me", "id": message_id, "format": "full"})
    return [row for body in html_bodies(message["payload"]) for row in table_rows(body)]


def main() -> None:
    with ThreadPoolExecutor(6) as pool:
        # Replies quote earlier tables: one IRN is one filing however often it was mailed.
        filings = {(irn, name): code for rows in pool.map(mailed, message_ids()) for irn, name, code in rows}
    counts: Counter[tuple[str, str]] = Counter(
        (key, code) for (_, name), code in filings.items() if (key := run.name_key(Path(name).stem)))
    history = run.read_history()
    for (key, code), times in counts.items():
        codes = history.setdefault(key, {})
        codes[code] = max(codes.get(code, 0), times)
    run.history_path().parent.mkdir(parents=True, exist_ok=True)
    run.write_json_atomic(run.history_path(), history)
    print(f"{len(filings)} filed documents read; {len(history)} file names in {run.history_path()}")


if __name__ == "__main__":
    main()
