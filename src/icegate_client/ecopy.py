"""Search and download ICEGATE Shipping Bill and Bill of Entry e-copies."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from .shared.errors import IcegateError
from .shared.session import IcegateSession


DOCUMENT_TYPES = {"SB": "SB", "BE": "BE", "GATEPASS": "LEOGate"}


class ECopyCache:
    """Remember the portal user ID for each searched IRN, scoped to an account.

    One small JSON index per account (IRN hash to user ID), rewritten only when a search brings something
    new, so repeated polling writes nothing. Older per-IRN files are still read.
    """

    MAX_ENTRIES = 5000

    def __init__(self, state_dir: Path, account: str) -> None:
        account_hash = hashlib.sha256(account.casefold().encode()).hexdigest()
        self.directory = state_dir / "ecopy" / account_hash
        self.index = self.directory / "index.json"

    @staticmethod
    def _key(irn: str) -> str:
        return hashlib.sha256(irn.encode()).hexdigest()

    def _load(self) -> dict[str, str]:
        try:
            data = json.loads(self.index.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, str)} if isinstance(data, dict) else {}

    def remember(self, rows: list[dict[str, Any]]) -> None:
        known = self._load()
        changed = False
        for row in rows:
            irn, user_id = row.get("irn"), row.get("userId")
            if not isinstance(irn, str) or not irn.strip() or not isinstance(user_id, str) or not user_id.strip():
                continue
            key = self._key(irn)
            if known.get(key) != user_id:
                known.pop(key, None)  # newest entries last, so the oldest are dropped first
                known[key] = user_id
                changed = True
        if not changed:
            return
        known = dict(list(known.items())[-self.MAX_ENTRIES:])
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        fd, temporary = tempfile.mkstemp(dir=self.directory, prefix=".ecopy-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as out:
                json.dump(known, out)
            os.replace(temporary, self.index)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def user_id(self, irn: str) -> str | None:
        if found := self._load().get(self._key(irn)):
            return found.strip() or None
        try:  # a file left by an older version
            return (self.directory / self._key(irn)).read_text(encoding="utf-8").strip() or None
        except FileNotFoundError:
            return None


class ECopyClient:
    def __init__(self, session: IcegateSession) -> None:
        self.session = session

    def search_by_date(self, kind: str, start: date, end: date) -> list[dict[str, Any]]:
        if start > end:
            raise IcegateError("start date must not be after end date")
        return self._search("searchByDate", kind, {
            "fromDate": _portal_date(start), "toDate": _portal_date(end),
        })

    def search_by_job(self, kind: str, location: str, number: str, job_date: date) -> list[dict[str, Any]]:
        if not location.strip() or not number.strip():
            raise IcegateError("location and job number are required")
        return self._search("searchByJobNumber", kind, {
            "location": location.strip(), "jobNumber": number.strip(), "jobDate": _portal_date(job_date),
        })

    def download_ack(self, filename: str) -> bytes:
        if not filename or filename in {".", ".."} or any(c in filename for c in "/\\\x00"):
            raise IcegateError("invalid acknowledgement filename")
        return self._download(
            "/dashboard-utility/download-utility/downloadAckFile",
            {"icegateId": self.session.settings.icegate_id, "fileName": filename},
            signed=False,
        )

    def download_signed(self, irn: str, user_id: str) -> bytes:
        if not irn.strip() or not user_id.strip():
            raise IcegateError("IRN and user ID are required for a signed copy")
        return self._download(
            "/esanchit/getDocument", {"userId": user_id, "irn": irn}, signed=True
        )

    def _download(self, path: str, payload: dict[str, str], *, signed: bool) -> bytes:
        response = self.session.send(
            "POST", self.session.url(path), json_body=payload,
            headers=self.session.auth_headers(), timeout=120,
        )
        if response.status_code == 409:
            raise IcegateError("e-copy document is being retrieved by the portal; retry in about 60 minutes")
        if response.status_code != 200:
            raise IcegateError(f"e-copy download failed with HTTP {response.status_code}")
        content = response.content
        content_type = response.headers.get("Content-Type", "").lower()
        if not content or "json" in content_type or "html" in content_type:
            raise IcegateError("e-copy download returned an error or empty response")
        if signed and not content.startswith(b"%PDF-"):
            raise IcegateError("signed e-copy response is not a PDF")
        return content

    def _search(self, action: str, kind: str, filters: dict[str, str]) -> list[dict[str, Any]]:
        if kind not in DOCUMENT_TYPES:
            raise IcegateError("document type must be SB, BE or GATEPASS")
        response = self.session.send(
            "POST", self.session.url("/dashboard-utility/download-utility/" + action),
            json_body={**filters, "documentType": DOCUMENT_TYPES[kind], "icegateId": self.session.settings.icegate_id},
            headers=self.session.auth_headers(),
        )
        if response.status_code != 200:
            raise IcegateError(f"e-copy search failed with HTTP {response.status_code}")
        try:
            records = response.json()
        except ValueError:
            raise IcegateError("e-copy search returned invalid JSON") from None
        if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
            raise IcegateError("e-copy search returned an unexpected response")
        today = datetime.now(ZoneInfo("Asia/Kolkata")).date()
        for row in records:
            for key in ("jobDate", "docDate"):
                if row.get(key):
                    row[key] = real_date(row[key], today)
        return records


# TEMPORARY (December 2026): remove once ICEGATE stops returning 2027 for the last days of 2026.
def real_date(value: object, today: date) -> object:
    """ICEGATE writes the week-year for the days sharing a week (Sunday first) with 1 January:
    28-12-2026 comes back as 28-12-2027. Such a future date is put back a year; anything else is unchanged."""
    if not isinstance(value, str):
        return value
    try:
        day = datetime.strptime(value.strip(), "%d-%m-%Y").date()
    except ValueError:
        return value
    if day <= today or day.month != 12:
        return value
    new_year = date(day.year, 1, 1)
    real = day.replace(year=day.year - 1)
    if real < new_year - timedelta(days=(new_year.weekday() + 1) % 7):
        return value
    return real.strftime("%d-%m-%Y")


def _portal_date(value: date) -> str:
    return value.isoformat() + "T00:00:00.000Z"
