#!/usr/bin/env bash
# One scheduled HUNT cycle on a fresh Claude Code cloud machine. The Google Sheet is the only saved copy of
# the data; MongoDB here is a temporary engine on this machine that is thrown away when the machine stops.
#
#   1. start a temporary MongoDB (Docker) on this machine
#   2. run one cycle: load every tab of the Sheet, run (fill-only unless SUBMIT_MODE=auto_submit),
#      write every collection back to the Sheet (backend/scripts/run_cycle.py --sheet)
#
# Needs in the environment: HUNT_USER_EMAIL, AUTH_SECRET,
# ANTHROPIC_API_KEY (GEMINI_API_KEY optional). The Sheet holds personal data: share it with no one else.
set -euo pipefail

BACKEND="$(cd "$(dirname "$0")/.." && pwd)"
# Two ways to reach the Sheet: HUNT_STATE_FILE (a Claude session copies the tabs to and from this JSON file
# with its Google Sheets connector), or HUNT_SHEET_ID + GOOGLE_SERVICE_ACCOUNT_JSON (direct API access).
if [ -n "${HUNT_STATE_FILE:-}" ]; then
  STATE_ARGS=(--state-file "$HUNT_STATE_FILE")
else
  : "${HUNT_SHEET_ID:?set HUNT_SHEET_ID or HUNT_STATE_FILE}" "${GOOGLE_SERVICE_ACCOUNT_JSON:?set GOOGLE_SERVICE_ACCOUNT_JSON}"
  STATE_ARGS=(--sheet)
fi
: "${HUNT_USER_EMAIL:?set HUNT_USER_EMAIL}"

retry() { local n=0; until "$@"; do n=$((n + 1)); [ "$n" -ge 4 ] && return 1; sleep $((n * 10)); done; }

if ! docker info >/dev/null 2>&1; then
  (sudo -n dockerd >/tmp/dockerd.log 2>&1 &) || (dockerd >/tmp/dockerd.log 2>&1 &)
  for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 1; done
fi
retry docker pull -q mongo:7
docker rm -f hunt-mongo >/dev/null 2>&1 || true
docker run -d --name hunt-mongo -p 127.0.0.1:27017:27017 mongo:7 >/dev/null
for _ in $(seq 1 30); do docker exec hunt-mongo mongosh --quiet --eval 'db.runCommand({ping:1}).ok' >/dev/null 2>&1 && break; sleep 1; done
trap 'docker rm -f hunt-mongo >/dev/null 2>&1 || true' EXIT

export MONGODB_URI="mongodb://127.0.0.1:27017"
cd "$BACKEND"
python scripts/run_cycle.py "${STATE_ARGS[@]}" --email "$HUNT_USER_EMAIL" "$@"
