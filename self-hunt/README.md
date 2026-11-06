# Self Hunt

The `self-hunt` branch holds the research and plan for an always-on AI freelancer that finds paid online work, does it, and gets paid. It moves milestone by milestone: ₹1, ₹100, ₹1,000, then scale.

**Status:** research and plan only. Nothing is built yet.

- [research.md](research.md): what earlier agent experiments earned, platform terms, outreach law, India payment rails and costs, all cited with confidence labels.
- [plan.md](plan.md): the 4-layer architecture, the milestones with kill criteria, the human-only steps and the risks.

On the server:

```bash
git pull origin self-hunt
```

Rules that apply to anything built here:
- Personal Gmail only (`umeshratansinghsugara@gmail.com`).
- No Vidysea code or data, and no edtech clients.
- Every outward action (send, signup, login, payment) is Umesh's until he records a new dated rule.

## Run it daily

Self Hunt only reads public feeds (GET) and opens one GitHub issue per day in `umesh-sugara/hunt`. It never sends, signs in or submits anything. Everything below runs from the `self-hunt/` directory with Python 3.11+ (stdlib only, no install step).

**Local run**

```bash
python -m selfhunt daily                 # writes digests/<date>.md, appends data/ledger.jsonl, no issue
python -m selfhunt daily --open-issue    # same, plus one issue in umesh-sugara/hunt (needs `gh` logged in as umesh-sugara)
python -m pytest -q tests                # offline tests, no network
```

**Windows Task Scheduler fallback** (use if the cloud routine hits usage or network limits). Run once in PowerShell, adjusting the clone path:

```powershell
schtasks /Create /SC DAILY /ST 07:00 /TN "SelfHuntDaily" /TR "cmd /c cd /d C:\path\to\hunt\self-hunt && python -m selfhunt daily --open-issue"
```

Task Scheduler uses the PC's local time; set it to 07:00 IST or adjust `/ST`. Before the first scheduled run, do one manual `python -m selfhunt daily` to confirm the digest looks right.

**Cloud routine (human steps, Umesh does these)**

1. On claude.ai, connect GitHub as `umesh-sugara` and allow the `hunt` repository.
2. Create a new routine, schedule it daily at 07:00 IST.
3. Paste the body of [routine/PROMPT.md](routine/PROMPT.md) as the routine prompt.
4. Run it once by hand and check that one "Self Hunt digest <date>" issue appears in `umesh-sugara/hunt` and GitHub emails the personal Gmail.
5. If a day brings no issue, or the routine reports an error, fall back to the Task Scheduler command above.

The routine's prompt only runs the command above. It does not commit or push, so each cloud run starts from the committed ledger; run `git pull origin self-hunt` on the server or PC if you want the local ledger to match what you have marked.

**Kill switch**

```bash
python -m selfhunt summary
```

Prints the milestone (M0 to M3), spend, revenue and the kill-switch state as JSON. The switch fires at 1,000 rupees spent with no revenue, or 60 days with no revenue. When it shows fired, disable the routine or scheduled task and stop outreach; do not resume without a new dated decision.

