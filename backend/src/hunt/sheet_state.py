"""Keep HUNT's saved data in a Google Sheet instead of a hosted database.

A scheduled cloud run uses a temporary MongoDB on the cloud machine as its working engine and throws it away
afterwards. The Google Sheet is the only lasting copy of the data:

* `load_into_db` (start of a run) reads every tab and fills the temporary database;
* `save_from_db` (end of a run) writes every collection back, one tab per collection.

Each row is one document. The first columns are readable (company, title, status ...) so the Sheet doubles as
a report; the `doc` column holds the full document as MongoDB extended JSON, which is what is loaded back.
A document longer than one cell (Sheets caps a cell at 50,000 characters) continues in doc_2, doc_3, ...

Access is a Google service account: GOOGLE_SERVICE_ACCOUNT_JSON (the key file's contents) and HUNT_SHEET_ID
(the id in the Sheet URL); the Sheet must be shared with the service account's email as Editor.
"""
from __future__ import annotations

import json
import os
from typing import Any, Protocol

from bson import json_util

CELL_LIMIT = 45_000          # below Sheets' 50,000 characters per cell
READABLE: dict[str, list[str]] = {
    "jobs": ["company", "title", "status", "source", "rank_score", "url", "discovered_at"],
    "applications": ["platform", "status", "tier", "skip_reason", "attempted_at", "submitted_at", "job_id"],
    "daily_runs": ["date_ist", "state", "phase", "error", "finished_at"],
    "rate_limit_state": ["platform", "date_iso", "count"],
}
# Web-app login sessions are never written to the Sheet: a cloud run does not need them.
SKIP = {"sessions"}
# Compact mode (data carried through a Claude session's context): only what must survive between runs.
# Discovered jobs are fetched again next run; artifacts and events are rebuilt; the blacklist is re-seeded.
COMPACT_SKIP = SKIP | {"agent_events", "tailored_artifacts", "company_blacklist", "email_messages",
                       "coach_sessions", "resume_packet_reviews"}
COMPACT_DAILY_RUNS = 60   # hourly runs: more than two days, so today's total is always known
# Tab order: the ones a person reads first.
FIRST_TABS = ["applications", "jobs", "daily_runs"]


class SheetClient(Protocol):
    def tabs(self) -> list[str]: ...
    def read(self, tab: str) -> list[list[str]]: ...
    def write(self, tab: str, rows: list[list[Any]]) -> None: ...


class FileSheetClient:
    """The same tabs kept in one local JSON file ({tab: rows}).

    Used when a Claude session moves the data to and from the Google Sheet with its own Sheets connector
    (no service account): Claude writes the tabs it read into this file, Hunt runs, Claude writes the file's
    tabs back to the Sheet."""

    def __init__(self, path: str) -> None:
        self.path = path
        try:
            with open(path, encoding="utf-8") as handle:
                self.data: dict[str, list[list[Any]]] = json.load(handle)
        except FileNotFoundError:
            self.data = {}
        self._original = json.loads(json.dumps(self.data))

    def changed_tabs(self) -> list[str]:
        """Tabs whose rows differ from what was loaded: the only ones Claude needs to write back."""
        def norm(rows):
            return [[("" if c is None else str(c)) for c in row] for row in rows or []]
        def trim(rows):   # the Sheets API drops trailing empty cells; compare as it returns them
            return [row[:max((i + 1 for i, c in enumerate(row) if c != ""), default=0)] for row in norm(rows)]
        return [tab for tab in self.data if trim(self.data[tab]) != trim(self._original.get(tab))]

    def tabs(self) -> list[str]:
        return list(self.data)

    def read(self, tab: str) -> list[list[str]]:
        return [[("" if cell is None else str(cell)) for cell in row] for row in self.data.get(tab, [])]

    def write(self, tab: str, rows: list[list[Any]]) -> None:
        self.data[tab] = rows
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(self.data, handle, ensure_ascii=False)


class GoogleSheetClient:
    """Google Sheets API v4 through google-api-python-client (already a backend dependency)."""

    def __init__(self, sheet_id: str, service_account_info: dict) -> None:
        from google.oauth2 import service_account
        from googleapiclient.discovery import build
        creds = service_account.Credentials.from_service_account_info(
            service_account_info, scopes=["https://www.googleapis.com/auth/spreadsheets"])
        self.sheet_id = sheet_id
        self.api = build("sheets", "v4", credentials=creds, cache_discovery=False).spreadsheets()

    @classmethod
    def from_env(cls) -> "GoogleSheetClient":
        sheet_id = os.environ.get("HUNT_SHEET_ID", "").strip()
        raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
        if not sheet_id or not raw:
            raise RuntimeError("Set HUNT_SHEET_ID and GOOGLE_SERVICE_ACCOUNT_JSON")
        return cls(sheet_id, json.loads(raw))

    def tabs(self) -> list[str]:
        meta = self.api.get(spreadsheetId=self.sheet_id, fields="sheets.properties.title").execute()
        return [sheet["properties"]["title"] for sheet in meta.get("sheets", [])]

    def read(self, tab: str) -> list[list[str]]:
        result = self.api.values().get(spreadsheetId=self.sheet_id, range=f"'{tab}'").execute()
        return result.get("values", [])

    def write(self, tab: str, rows: list[list[Any]]) -> None:
        if tab not in self.tabs():
            self.api.batchUpdate(spreadsheetId=self.sheet_id,
                                 body={"requests": [{"addSheet": {"properties": {"title": tab}}}]}).execute()
        self.api.values().clear(spreadsheetId=self.sheet_id, range=f"'{tab}'").execute()
        if rows:
            self.api.values().update(spreadsheetId=self.sheet_id, range=f"'{tab}'!A1",
                                     valueInputOption="RAW", body={"values": rows}).execute()


def _plain(value: Any) -> Any:
    """A readable cell value; the full document is in the doc columns."""
    if value is None:
        return ""
    if isinstance(value, (int, float, bool, str)):
        return value
    return str(value)


def to_rows(collection: str, docs: list[dict]) -> list[list[Any]]:
    readable = READABLE.get(collection, [])
    encoded = [json_util.dumps(doc, json_options=json_util.CANONICAL_JSON_OPTIONS) for doc in docs]
    parts = [[text[i:i + CELL_LIMIT] for i in range(0, len(text), CELL_LIMIT)] or [""] for text in encoded]
    width = max((len(p) for p in parts), default=1)
    header = ["_id", *readable, "doc", *[f"doc_{n}" for n in range(2, width + 1)]]
    rows: list[list[Any]] = [header]
    for doc, chunks in zip(docs, parts):
        rows.append([str(doc.get("_id", "")), *[_plain(doc.get(field)) for field in readable], *chunks])
    return rows


def from_rows(rows: list[list[str]]) -> list[dict]:
    if not rows:
        return []
    header = rows[0]
    if "doc" not in header:
        raise ValueError("tab has no doc column")
    start = header.index("doc")
    return [json_util.loads("".join(row[start:])) for row in rows[1:] if len(row) > start and row[start]]


async def load_into_db(db, client: SheetClient) -> dict[str, int]:
    """Fill an empty database from the Sheet. Tabs without a doc column (notes, charts) are ignored."""
    counts: dict[str, int] = {}
    for tab in client.tabs():
        rows = client.read(tab)
        if tab in SKIP or not rows or "doc" not in rows[0]:
            continue
        docs = from_rows(rows)
        await db[tab].delete_many({})
        if docs:
            await db[tab].insert_many(docs)
        counts[tab] = len(docs)
    return counts


def _compact(name: str, docs: list[dict]) -> list[dict]:
    if name == "jobs":
        kept = []
        for doc in docs:
            if doc.get("status") == "discovered":
                continue
            if doc.get("status") not in ("shortlisted",):   # finished jobs: the description is not needed again
                doc = {**doc, "description": ""}
            kept.append(doc)
        return kept
    if name == "daily_runs":
        return sorted(docs, key=lambda d: str(d.get("date_ist", "")))[-COMPACT_DAILY_RUNS:]
    return docs


async def save_from_db(db, client: SheetClient, *, compact: bool = False) -> dict[str, int]:
    """Write every collection to its own tab. An empty collection writes just the header row.
    compact: keep only what must survive between runs (see COMPACT_SKIP and _compact)."""
    skip = COMPACT_SKIP if compact else SKIP
    names = sorted(n for n in await db.list_collection_names() if n not in skip)
    ordered = [n for n in FIRST_TABS if n in names] + [n for n in names if n not in FIRST_TABS]
    counts: dict[str, int] = {}
    for name in ordered:
        docs = await db[name].find({}).sort("_id", 1).to_list(None)
        if compact:
            docs = _compact(name, docs)
        client.write(name, to_rows(name, docs))
        counts[name] = len(docs)
    return counts
