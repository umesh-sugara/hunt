"""Google Sheet as the saved copy of HUNT's data: rows round-trip documents exactly."""
from datetime import datetime, timezone

from bson import ObjectId

from hunt import sheet_state


class FakeSheet:
    def __init__(self):
        self.data: dict[str, list[list]] = {}
    def tabs(self):
        return list(self.data)
    def read(self, tab):
        # Sheets returns strings and drops trailing empty cells
        rows = [[("" if c is None else str(c)) for c in row] for row in self.data[tab]]
        return [row[:max((i + 1 for i, c in enumerate(row) if c != ""), default=0)] for row in rows]
    def write(self, tab, rows):
        self.data[tab] = rows


def test_rows_round_trip_types_and_long_documents():
    oid = ObjectId()
    when = datetime(2026, 12, 15, 10, 30, tzinfo=timezone.utc)
    docs = [{"_id": oid, "company": "Acme", "title": "ML", "status": "applied", "rank_score": 0.9,
             "discovered_at": when, "description": "x" * (sheet_state.CELL_LIMIT * 2 + 10), "tags": ["a"]},
            {"_id": ObjectId(), "company": "Foo", "title": "AI", "status": "discovered"}]
    rows = sheet_state.to_rows("jobs", docs)
    assert rows[0][:4] == ["_id", "company", "title", "status"]
    assert rows[0][-3:] == ["doc", "doc_2", "doc_3"]
    assert rows[1][1:4] == ["Acme", "ML", "applied"]
    assert all(len(str(cell)) <= sheet_state.CELL_LIMIT for row in rows for cell in row)
    sheet = FakeSheet(); sheet.write("jobs", rows)
    back = sheet_state.from_rows(sheet.read("jobs"))
    assert back[0]["_id"] == oid and back[0]["description"] == docs[0]["description"]
    assert back[0]["discovered_at"].replace(tzinfo=timezone.utc) == when
    assert back[1] == docs[1]


async def test_save_and_load_through_a_database(app):
    from hunt.config import get_settings
    from hunt.db import get_client
    db = get_client()[get_settings().mongodb_db_name]
    await db["applications"].insert_one({"platform": "greenhouse", "status": "submitted", "job_id": "j1"})
    await db["jobs"].insert_one({"company": "Acme", "title": "ML", "status": "applied"})
    sheet = FakeSheet()
    saved = await sheet_state.save_from_db(db, sheet)
    assert saved["applications"] == 1 and saved["jobs"] == 1
    assert list(sheet.data)[:2] == ["applications", "jobs"]       # readable tabs first
    sheet.data["Notes"] = [["anything a person typed"]]           # tabs without a doc column are ignored
    for name in await db.list_collection_names():
        await db[name].drop()
    loaded = await sheet_state.load_into_db(db, sheet)
    assert loaded["applications"] == 1 and "Notes" not in loaded
    assert (await db["jobs"].find_one({}))["company"] == "Acme"


async def test_compact_file_state_keeps_only_what_must_survive(app, tmp_path):
    from hunt.config import get_settings
    from hunt.db import get_client
    db = get_client()[get_settings().mongodb_db_name]
    await db["jobs"].insert_many([
        {"company": "A", "status": "discovered", "description": "long"},
        {"company": "B", "status": "shortlisted", "description": "needed for tailoring"},
        {"company": "C", "status": "applied", "description": "done"},
    ])
    await db["agent_events"].insert_one({"kind": "x"})
    await db["sessions"].insert_one({"token": "secret"})
    path = tmp_path / "state.json"
    saved = await sheet_state.save_from_db(db, sheet_state.FileSheetClient(str(path)), compact=True)
    assert saved["jobs"] == 2 and "agent_events" not in saved and "sessions" not in saved
    jobs = {d["company"]: d for d in sheet_state.from_rows(sheet_state.FileSheetClient(str(path)).read("jobs"))}
    assert jobs["B"]["description"] == "needed for tailoring" and jobs["C"]["description"] == ""
