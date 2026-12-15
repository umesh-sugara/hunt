# Scheduled HUNT run (Claude Code cloud + Google Sheets connector)

A scheduled task starts a fresh Claude Code cloud session with the Google Sheets connector. Claude follows these
steps. The Google Sheet is the only saved copy of HUNT's data; the MongoDB started here is a temporary engine.

- Sheet: **Hunt data**, id `1sG5G53JwhWaVn9PEpcPlcl8P3cc9m9scziG7nJaBJGU`
- HUNT user: `umeshratansinghsugara@gmail.com`
- Mode: whatever `SUBMIT_MODE` / `ATS_AUTO_SUBMIT` say in the environment (default fill-only, nothing submitted).
  Never change them in a run.

## 1. Read the Sheet into a state file

1. `get_spreadsheet` with fields `sheets.properties.title` to list the tabs.
2. `get_values` for each tab (range = the tab name, e.g. `jobs`).
3. Write `/tmp/hunt-state.json` as `{"<tab>": <values exactly as returned>, ...}`. Copy cell text exactly; the
   `doc` columns are JSON that is loaded back as-is. A tab with no values is `[]`.

## 2. Run one cycle

```bash
cd backend && pip install -q -e .
HUNT_STATE_FILE=/tmp/hunt-state.json HUNT_USER_EMAIL=umeshratansinghsugara@gmail.com \
  bash scripts/cloud_cycle.sh --bootstrap --daily-target 200
```

`--daily-target 200` ends the run at once (nothing to write back) when today's submitted + prepared total
has reached 200. `--bootstrap` creates the user from `data/resume/master.yaml` only when the Sheet has none (first run).
The last line printed is `{"sheet_saved": ..., "changed_tabs": [...]}`; the JSON report above it is the run summary.
If the script fails before that line, do not write anything to the Sheet: report the error and stop.

## 3. Write the changed tabs back

For each tab in `changed_tabs` only, from `/tmp/hunt-state.json`:

1. If the tab does not exist, `update_spreadsheet` with `addSheet`.
2. `batch_clear_values` on the tab, then `update_values` with range `<tab>!A1` and the tab's rows.

Copy the rows exactly as they are in the file.

## 4. Report

Reply with a short summary: run state, jobs discovered, packets prepared, applications submitted (should be 0
in fill-only mode), failures, and any blocker (blocked network host, missing key).
