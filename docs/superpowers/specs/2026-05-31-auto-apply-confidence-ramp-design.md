# Auto-Apply Confidence Ramp Design

Date: 2026-05-31
Status: Draft approved for planning after user said "go"

## Goal

HUNT should help apply to many current job openings with a role-dedicated,
ATS-friendly resume for every profile. The system should use Codex intelligence,
MCP/background threads, and the existing HUNT backend instead of requiring a new
OpenAI API key. It should auto-submit eventually, but first show the tailored
resume packets until the user has confidence.

## Current State

The repository already has the important building blocks:

- `data/resume/master.yaml` is the RenderCV master resume source.
- `backend/src/hunt/apply/orchestrator.py` has `tailor_with_critic()`, which
  creates a tailored artifact, runs a critic loop, stores it, and can optionally
  call submit after pass.
- `backend/src/hunt/submit/orchestrator.py` has `run_daily_submits()` and
  `attempt_single()`, which apply safety gates before Playwright submission.
- Submit safety already includes blacklist, kill switch, active hours, platform
  rate limits, critic score gate, captcha handling, and `form_fill_only` versus
  `auto_submit`.
- Cockpit events already record tailor, critic, submit, captcha, and failure
  activity.

The missing pieces are a formal resume approval queue, a confidence ramp from
review-first to auto-submit, and a 5-minute Codex/MCP progress heartbeat.

## Operating Mode

The system has two phases.

### Phase 1: Review-First Pilot

The first 10 eligible applications must stop after generating the tailored
resume packet. For each job, HUNT/Codex shows:

- job title, company, source platform, location, and URL
- concise JD summary
- tailored resume PDF path and YAML/artifact id
- matched JD keywords and missing important keywords
- critic verdict, score, and issues
- risk notes, including unsupported claims, suspicious company signals, unknown
  platform selectors, salary/location mismatch, or duplicate application risk

The user can approve, reject, or request edits. Only approved packets proceed to
submission.

### Phase 2: Trusted Auto-Submit

After 10 user-approved packets with no serious resume-quality incidents, the
system may auto-submit jobs that pass all gates. It must still stop for:

- critic verdict not `pass`
- critic score below the submit gate
- any unsupported or fabricated claim
- unknown or stale platform selector
- captcha or login issue
- blacklisted company
- suspicious or low-legitimacy job
- duplicate application
- salary, location, seniority, or visa mismatch
- missing tailored resume PDF/artifact

The user can return to review-first mode at any time by enabling the kill switch
or changing the confidence setting.

## Job Discovery

Discovery runs as Codex/MCP background work, not as blind direct submission.
Subagents should be used for independent discovery streams:

- LinkedIn and LinkedIn Easy Apply
- Naukri
- Indeed
- Wellfound
- Foundit
- manual URLs pasted by the user

Each discovery subagent returns structured candidates with source URL, title,
company, platform, JD text, location, work mode, salary if present, and basic
legitimacy notes. Candidates are inserted or updated as HUNT jobs, then the
existing matcher ranks them.

## Resume Packet Requirements

Every apply attempt must have a job-specific packet:

- tailored resume generated from `data/resume/master.yaml` or the stored persona
- ATS-safe PDF output, preferably RenderCV when the packet is file-based
- no images, columns that break parsing, or unsupported formatting
- keyword coverage measured against the JD
- no unsupported experience, skills, dates, employers, education, awards, or
  metrics
- stable artifact id linked to the `Application` row

For the review-first phase, the packet summary must be readable without opening
the PDF, but the PDF path must be provided for visual inspection.

## Submission Flow

For each eligible job:

1. Confirm job is not duplicate, blacklisted, suspicious, or outside constraints.
2. Generate the tailored resume packet.
3. Run critic and ATS checks.
4. If in Phase 1, queue packet for user review.
5. If approved or in Phase 2, reserve platform rate limit.
6. Start Playwright session with platform cookies.
7. Fill/upload resume and answer screening questions using only grounded facts.
8. Submit automatically only when the platform path is verified and all gates pass.
9. Persist `Application` status and emit cockpit events.

If any browser selector is stale, the system stops that platform and reports it
as a manual blocker instead of guessing.

## 5-Minute Tracking

A Codex heartbeat automation should wake this thread every 5 minutes while a run
is active. The heartbeat report should include:

- jobs discovered since last report
- jobs shortlisted and queued
- resume packets generated
- packets waiting for review
- packets approved or rejected
- applications submitted
- applications prepared but not submitted
- failures with reason
- captcha/login/manual blockers
- per-platform rate-limit usage
- next action

The tracker should use current HUNT state and cockpit/application data as truth,
not stale assumptions from prior messages.

## Data Model Additions

Add a confidence/review state around tailored artifacts or applications:

- `review_required`: bool
- `review_status`: `pending`, `approved`, `rejected`, `edit_requested`, `auto`
- `review_notes`: optional string
- `reviewed_at`: optional datetime
- `reviewed_by`: optional user id or local user marker
- `confidence_phase`: `review_first` or `trusted_auto`
- `approved_packet_count`: derived or persisted per user

This can be implemented as fields on `TailoredArtifact`, fields on
`Application`, or a small new `ResumePacketReview` collection. The recommended
implementation is a dedicated review collection so existing submit records stay
focused on submission outcomes.

## UI Additions

Add a review queue in the submit area:

- packet list grouped by pending, approved, rejected, and auto
- open PDF/download PDF action
- approve, reject, request edit buttons
- critic score and issue badges
- matched/missing keywords
- platform and company risk badges

The existing submit page remains the operational dashboard.

## Automation and Subagents

Use MCP/background capabilities in two layers:

- Background Codex threads for discovery and optional platform selector audits.
- A heartbeat automation attached to this thread for 5-minute progress reports.

Subagents must not mutate application state directly except through documented
HUNT APIs or agreed scripts. They should return structured findings and evidence
so the main orchestrator can decide.

## Safety Rules

- No fabricated resume claims.
- No final submit if the tailored packet is missing or critic fails.
- No blind selector guessing.
- No applications to blacklisted companies.
- No repeated apply to the same company/job URL.
- No auto-submit during review-first phase without explicit packet approval.
- No hiding failures in aggregate counts.

## Success Criteria

The feature is done only when all of the following are verified:

- At least one live or fixture JD produces a role-specific ATS resume packet.
- The packet can be reviewed before submit in Phase 1.
- Approved packets can flow into the existing submit orchestrator.
- The first 10 approved packets remain review-gated.
- After the threshold, clean jobs can move to trusted auto mode.
- The 5-minute heartbeat reports real counts from current state.
- Tests cover review gating, threshold transition, reject/edit states, and
  tracker summary counts.
- A dry run proves the system does not submit without required approval in
  review-first mode.

## Open Implementation Choices

Recommended defaults:

- Review threshold: 10 approved resume packets.
- Submit mode during pilot: controlled by the new review gate, with final
  submit allowed only after approval.
- Trusted auto mode: enabled only after threshold and only for clean jobs.
- Tracker cadence: 5 minutes while active.

These defaults can be changed later through configuration.
