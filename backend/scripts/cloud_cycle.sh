#!/usr/bin/env bash
# One scheduled HUNT cycle on a fresh Claude Code cloud machine, with no hosted database.
#
#   1. start a throwaway MongoDB (Docker) on this machine
#   2. load the previous state from the `hunt-state` branch (state/hunt.archive.gz), if there is one
#   3. run one cycle (backend/scripts/run_cycle.py; fill-only unless SUBMIT_MODE=auto_submit)
#   4. dump the database back to state/hunt.archive.gz and push it to `hunt-state`
#
# If MONGODB_URI is already set to a hosted database (e.g. MongoDB Atlas), steps 1, 2 and 4 are skipped.
# Needs: HUNT_USER_EMAIL, AUTH_SECRET, ANTHROPIC_API_KEY (GEMINI_API_KEY optional) in the environment.
# The archive holds personal data (persona, jobs, applications): keep the repository private.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
STATE_BRANCH="${HUNT_STATE_BRANCH:-hunt-state}"
STATE_DIR="$(mktemp -d)"
ARCHIVE="state/hunt.archive.gz"
DB_NAME="${MONGODB_DB_NAME:-hunt_platform}"
LOCAL_DB=0

retry() { local n=0; until "$@"; do n=$((n + 1)); [ "$n" -ge 4 ] && return 1; sleep $((n * 5)); done; }

if [ -z "${MONGODB_URI:-}" ]; then
  LOCAL_DB=1
  if ! docker info >/dev/null 2>&1; then
    (sudo -n dockerd >/tmp/dockerd.log 2>&1 &) || (dockerd >/tmp/dockerd.log 2>&1 &)
    for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 1; done
  fi
  retry docker pull -q mongo:7
  docker rm -f hunt-mongo >/dev/null 2>&1 || true
  docker run -d --name hunt-mongo -p 127.0.0.1:27017:27017 mongo:7 >/dev/null
  for _ in $(seq 1 30); do docker exec hunt-mongo mongosh --quiet --eval 'db.runCommand({ping:1}).ok' >/dev/null 2>&1 && break; sleep 1; done
  export MONGODB_URI="mongodb://127.0.0.1:27017"

  cd "$REPO_ROOT"
  if retry git fetch -q origin "$STATE_BRANCH" 2>/dev/null; then
    git worktree add -q "$STATE_DIR/wt" FETCH_HEAD
    if [ -f "$STATE_DIR/wt/$ARCHIVE" ]; then
      docker exec -i hunt-mongo mongorestore --quiet --gzip --archive --drop --nsInclude="$DB_NAME.*" < "$STATE_DIR/wt/$ARCHIVE"
      echo "state: restored from $STATE_BRANCH"
    fi
  else
    echo "state: no $STATE_BRANCH branch yet, starting empty"
  fi
fi

cd "$REPO_ROOT/backend"
set +e
python scripts/run_cycle.py --email "${HUNT_USER_EMAIL:?set HUNT_USER_EMAIL}" | tee "$STATE_DIR/report.json"
STATUS=${PIPESTATUS[0]}
set -e

if [ "$LOCAL_DB" = 1 ]; then
  cd "$REPO_ROOT"
  [ -d "$STATE_DIR/wt" ] || { git worktree add -q --detach "$STATE_DIR/wt" && git -C "$STATE_DIR/wt" checkout -q --orphan "$STATE_BRANCH" && git -C "$STATE_DIR/wt" rm -rqf . ; }
  mkdir -p "$STATE_DIR/wt/state"
  docker exec hunt-mongo mongodump --quiet --gzip --archive --db="$DB_NAME" > "$STATE_DIR/wt/$ARCHIVE"
  cp "$STATE_DIR/report.json" "$STATE_DIR/wt/state/last-report.json" 2>/dev/null || true
  git -C "$STATE_DIR/wt" add state
  git -C "$STATE_DIR/wt" -c user.name="hunt-bot" -c user.email="hunt-bot@users.noreply.github.com" \
    commit -qm "state: cycle $(date -u +%Y-%m-%dT%H:%MZ) (exit $STATUS)" || true
  retry git -C "$STATE_DIR/wt" push -q origin "HEAD:refs/heads/$STATE_BRANCH"
  echo "state: saved to $STATE_BRANCH"
fi
exit "$STATUS"
