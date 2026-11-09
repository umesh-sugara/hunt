"use client";

import { useRouter } from "next/navigation";
import { API_BASE } from "../../../lib/api";
import { useEffect, useState, useRef } from "react";
import { useMe } from "../../../lib/auth";
import {
  type PacketReview,
  type ReviewDecision,
  useAddBlacklist,
  useApplications,
  useRetryApplication,
  useBlacklist,
  useConfidence,
  useDecideReview,
  useDeleteBlacklist,
  useKillSwitch,
  usePendingReviews,
  useRateLimits,
  useSetKillSwitch,
  useTriggerRun,
  useDailySchedule,
  useSaveDailySchedule,
  useDailyRuns,
} from "../../../lib/submit";

export default function SubmitPage() {
  const { data: user, isLoading } = useMe();
  const router = useRouter();
  const { data: applications } = useApplications();
  const { data: rateLimits } = useRateLimits();
  const { data: kill } = useKillSwitch();
  const { data: blacklist } = useBlacklist();
  const trigger = useTriggerRun();
  const retry = useRetryApplication();
  const setKill = useSetKillSwitch();
  const addBl = useAddBlacklist();
  const delBl = useDeleteBlacklist();
  const { data: pending } = usePendingReviews();
  const { data: confidence } = useConfidence();

  const [killReason, setKillReason] = useState("");
  const [newCompany, setNewCompany] = useState("");
  const [target, setTarget] = useState(100);
  const [lastSummary, setLastSummary] = useState<string | null>(null);

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user)
    return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  const handleRun = async () => {
    try {
      const summary = await trigger.mutateAsync(target);
      setLastSummary(
        `Prepared ${summary.prepared} · Submitted ${summary.submitted} · Considered ${summary.candidates_considered} (mode: ${summary.mode}) · ` +
        `skipped: bl=${summary.skipped_blacklist} dup=${summary.skipped_duplicate} level=${summary.skipped_level} hours=${summary.skipped_active_hours} ` +
        `cap=${summary.skipped_rate_limit} critic=${summary.skipped_critic} ` +
        `no_submitter=${summary.skipped_no_submitter} · failed=${summary.failed} · ` +
        `queued for review=${summary.queued_for_review} (already queued=${summary.skipped_in_review})` +
        (summary.captcha_paused.length ? ` · captcha=${summary.captcha_paused.join(",")}` : "")
      );
    } catch (e) {
      setLastSummary(`Error: ${(e as Error).message}`);
    }
  };

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Daily submit</h1>
        <button onClick={() => router.push("/dashboard")} className="text-sm underline text-muted">
          ← Dashboard
        </button>
      </header>

      <section className="space-y-3 border border-rule p-6">
        <h2 className="font-serif text-xl">Run now</h2>
        <p className="text-sm text-muted">
          Prepare shortlisted jobs and, where enabled, open or submit supported
          applications. Packets requiring review are queued first. Hosted Greenhouse,
          Lever, Ashby and Workday always require your final action.
        </p>
        <div className="flex items-center gap-3">
          <label className="text-sm text-muted">target</label>
          <input
            type="number"
            min={1}
            max={200}
            value={target}
            onChange={(e) => setTarget(Math.max(1, Math.min(200, Number(e.target.value) || 0)))}
            className="w-20 border-b border-rule bg-transparent py-1 outline-none focus:border-ink"
          />
          <button
            onClick={handleRun}
            disabled={trigger.isPending || kill?.enabled}
            className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            {trigger.isPending ? "Running…" : "Run pipeline"}
          </button>
        </div>
        {kill?.enabled && (
          <p className="text-sm text-accent">
            Kill switch ON ({kill.reason || "no reason given"}) — disable below to run.
          </p>
        )}
        {lastSummary && <p className="text-sm text-muted mt-2">{lastSummary}</p>}
      </section>

      <DailySchedulePanel />
      <section className="space-y-4 border border-rule p-6">
        <h2 className="font-serif text-xl">Review queue</h2>
        <p className="text-sm text-muted">
          Each platform starts in review-first. After {confidence?.[0]?.threshold ?? 10}
          approvals with no serious rejection, resume review can be skipped for that
          platform. A serious rejection resets it to review-first. Final submission
          depends on the platform and configured mode; hosted ATS forms always require
          your final action.
        </p>
        <div className="flex flex-wrap gap-2">
          {(confidence ?? []).map((c) => (
            <span
              key={c.platform}
              className={`text-xs border px-2 py-1 ${
                c.phase === "trusted_auto" ? "border-ink text-ink" : "border-rule text-muted"
              }`}
            >
              {c.platform} {c.approved}/{c.threshold} ·{" "}
              {c.phase === "trusted_auto" ? "trusted" : "review-first"}
              {c.pending ? ` · ${c.pending} pending` : ""}
            </span>
          ))}
        </div>
        {(pending ?? []).length === 0 ? (
          <p className="text-sm text-muted">Nothing waiting. Run the pipeline to fill the queue.</p>
        ) : (
          <ul className="space-y-4">
            {(pending ?? []).map((r) => (
              <ReviewCard key={r.id} review={r} />
            ))}
          </ul>
        )}
      </section>

      <section className="space-y-3 border border-rule p-6">
        <h2 className="font-serif text-xl">Per-platform rate limits (today)</h2>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-xs uppercase tracking-wider text-muted border-b border-rule">
              <th className="text-left py-2">Platform</th>
              <th className="text-right py-2">Used</th>
              <th className="text-right py-2">Cap</th>
              <th className="text-right py-2">Remaining</th>
            </tr>
          </thead>
          <tbody>
            {(rateLimits ?? []).map((r) => (
              <tr key={r.platform} className="border-b border-rule">
                <td className="py-2">{r.platform}</td>
                <td className="py-2 text-right">{r.used}</td>
                <td className="py-2 text-right text-muted">{r.cap}</td>
                <td className="py-2 text-right">{r.cap - r.used}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="space-y-3 border border-rule p-6">
        <h2 className="font-serif text-xl">Kill switch</h2>
        <p className="text-muted text-sm">
          Halts all submissions for this user until disabled. The file
          <code className="mx-1 text-ink">backend/data/STOP</code> on the backend host
          also halts globally (system-level override).
        </p>
        <div className="flex items-center gap-3">
          <input
            value={killReason}
            onChange={(e) => setKillReason(e.target.value)}
            placeholder="reason (optional)"
            className="flex-1 border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
          />
          <button
            onClick={() =>
              setKill.mutate({
                enabled: !(kill?.enabled ?? false),
                reason: killReason,
              })
            }
            className="border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition"
          >
            {kill?.enabled ? "Resume submits" : "Halt submits"}
          </button>
        </div>
      </section>

      <section className="space-y-3 border border-rule p-6">
        <h2 className="font-serif text-xl">Blacklist</h2>
        <p className="text-muted text-sm">
          Listed companies never receive auto-submitted applications. Globals
          are read-only (top-50 ToS-fragile companies).
        </p>
        <div className="flex items-center gap-3">
          <input
            value={newCompany}
            onChange={(e) => setNewCompany(e.target.value)}
            placeholder="company name"
            className="flex-1 border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
          />
          <button
            onClick={() => {
              if (!newCompany.trim()) return;
              addBl.mutate({ company_name: newCompany.trim() });
              setNewCompany("");
            }}
            disabled={!newCompany.trim() || addBl.isPending}
            className="border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            Add
          </button>
        </div>
        <ul className="text-sm divide-y divide-rule">
          {(blacklist ?? []).map((b) => (
            <li key={b.id} className="py-2 flex items-center justify-between">
              <span>
                {b.company_name_display}
                {b.is_global ? (
                  <span className="ml-2 text-xs uppercase tracking-wider text-muted">global</span>
                ) : null}
              </span>
              {!b.is_global && (
                <button
                  onClick={() => delBl.mutate(b.id)}
                  className="text-xs underline text-muted hover:text-accent"
                >
                  remove
                </button>
              )}
            </li>
          ))}
        </ul>
      </section>

      <section>
        {retry.isError && <p className="text-sm text-accent">{(retry.error as Error).message}</p>}
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-4">Recent applications</h2>
        <table className="w-full text-sm">
          <thead>
            <tr className="text-xs uppercase tracking-wider text-muted border-b border-rule">
              <th className="text-left py-2">When</th>
              <th className="text-left py-2">Platform</th>
              <th className="text-left py-2">Status</th>
              <th className="text-left py-2">Job</th>
            </tr>
          </thead>
          <tbody>
            {(applications ?? []).map((a) => (
              <tr key={a.id} className="border-b border-rule">
                <td className="py-2 text-muted">{new Date(a.attempted_at).toLocaleString()}</td>
                <td className="py-2">{a.platform}</td>
                <td className="py-2">
                  {a.error === "handoff_timeout" ? "Handoff expired; submission unconfirmed" : a.status}
                  {a.skip_reason && (
                    <span className="ml-2 text-xs text-muted">({a.skip_reason})</span>
                  )}
                </td>
                <td className="py-2">
                  <span className="mr-2">{a.job_title ? `${a.company ?? ""} · ${a.job_title}` : `Job ${a.job_id}`}</span>
                  {a.confirmation_url ? (
                    <a href={a.confirmation_url} target="_blank" className="underline">
                      view
                    </a>
                  ) : null}
                  {a.error && (
                    <span className="ml-2 text-muted">{a.error === "handoff_timeout" ? "Check the portal before another attempt" : a.error}</span>
                  )}
                  {!a.confirmation_url && !a.error && <span className="text-muted">—</span>}
                  {a.retry_eligible ? <button className="ml-2 underline" disabled={retry.isPending} onClick={() => retry.mutate(a.id)}>Retry approved packet</button> : a.retry_reason && <span className="ml-2 text-xs text-muted">{a.retry_reason}</span>}
                </td>
              </tr>
            ))}
            {(applications ?? []).length === 0 && (
              <tr>
                <td colSpan={4} className="py-4 text-muted text-center">
                  No applications yet. Click Run daily submits.
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </section>
    </main>
  );
}


function ReviewCard({ review }: { review: PacketReview }) {
  const decide = useDecideReview();
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);

  const run = async (body: ReviewDecision) => {
    setError(null);
    try {
      await decide.mutateAsync(body);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  return (
    <li id={`review-${review.id}`} className="border border-rule p-4 space-y-2">
      <div className="flex items-baseline justify-between gap-3">
        <div>
          <span className="font-serif text-lg">{review.company}</span>
          <span className="ml-2 text-sm">{review.title}</span>
        </div>
        <span className="text-xs uppercase tracking-wider text-muted">{review.platform}</span>
      </div>
      <p className="text-sm text-muted">
        critic {review.critic_verdict ?? "—"}
        {review.critic_score != null && ` · ${review.critic_score.toFixed(2)}`}
        {review.url && (
          <a href={review.url} target="_blank" className="ml-3 underline">job post</a>
        )}
        {review.pdf_url && (
          <a href={`${API_BASE}${review.pdf_url}`} target="_blank" className="ml-3 underline">
            open resume PDF
          </a>
        )}
      </p>
      {review.critic_issues.length > 0 && (
        <ul className="text-sm list-disc pl-5">
          {review.critic_issues.map((i) => <li key={i}>{i}</li>)}
        </ul>
      )}
      <p className="text-xs">
        <span className="text-muted">matched:</span> {review.matched_keywords.join(", ") || "—"}
        <span className="ml-3 text-muted">missing:</span>{" "}
        <span className="text-accent">{review.missing_keywords.join(", ") || "—"}</span>
      </p>
      {review.status === "edit_requested" ? (
        <div className="text-sm space-y-2">
          <p>Requested edit: {review.notes}</p>
          <p>Regeneration: {review.edit_state ?? "queued"}</p>
          {review.edit_error && <p className="text-accent">{review.edit_error}</p>}
          {review.replacement_review_id && review.edit_state === "completed" && <a className="underline" href={`#review-${review.replacement_review_id}`}>Review replacement resume</a>}
          {(review.edit_state !== "completed" && (!["running", "publishing"].includes(review.edit_state ?? "") || review.edit_error || (review.edit_started_at && Date.now() - Date.parse(review.edit_started_at) > 180_000))) && <button className="border border-rule px-4 py-2" disabled={decide.isPending} onClick={() => run({id: review.id, action: "regenerate"})}>Retry regeneration</button>}
        </div>
      ) : <>
      <input
        value={notes}
        onChange={(e) => setNotes(e.target.value)}
        placeholder="notes (needed for request edit)"
        className="w-full border-b border-rule bg-transparent py-1 text-sm outline-none focus:border-ink"
      />
      <div className="flex flex-wrap gap-2 pt-1">
        <button
          onClick={() => run({ id: review.id, action: "approve", notes: notes || undefined })}
          disabled={decide.isPending}
          className="border border-ink px-4 py-2 text-sm hover:bg-ink hover:text-paper transition disabled:opacity-40"
        >
          Approve &amp; continue
        </button>
        <button
          onClick={() => run({ id: review.id, action: "reject", notes: notes || undefined, serious: false })}
          disabled={decide.isPending}
          className="border border-rule px-4 py-2 text-sm hover:border-ink disabled:opacity-40"
        >
          Reject
        </button>
        <button
          onClick={() => run({ id: review.id, action: "reject", notes: notes || undefined, serious: true })}
          disabled={decide.isPending}
          className="border border-rule px-4 py-2 text-sm text-accent hover:border-accent disabled:opacity-40"
        >
          Reject (serious)
        </button>
        <button
          onClick={() => run({ id: review.id, action: "request-edit", notes })}
          disabled={decide.isPending || !notes.trim()}
          className="border border-rule px-4 py-2 text-sm hover:border-ink disabled:opacity-40"
        >
          Request edit
        </button>
      </div>
      </>}
      {error && <p className="text-sm text-accent">{error}</p>}
    </li>
  );
}

function DailySchedulePanel() {
  const schedule=useDailySchedule();
  const save=useSaveDailySchedule();
  const runs=useDailyRuns();
  const [enabled,setEnabled]=useState(false);
  const [hour,setHour]=useState(10);
  const [minute,setMinute]=useState(0);
  const [query,setQuery]=useState("");
  const [limit,setLimit]=useState(3);
  const [sources,setSources]=useState<("remotive"|"linkedin"|"greenhouse"|"lever"|"ashby")[]>(["greenhouse","ashby","lever","remotive","linkedin"]);
  const [email,setEmail]=useState(false);
  const hydrated=useRef(false);
  useEffect(()=>{
    if (!schedule.data || hydrated.current) return;
    hydrated.current=true;
    const s=schedule.data;
    setEnabled(s.daily_enabled);setHour(s.daily_hour_ist);setMinute(s.daily_minute_ist);
    setQuery(s.daily_query??"");setLimit(s.daily_prepare_limit);setSources(s.daily_sources);setEmail(s.daily_email_sync);
  },[schedule.data]);
  if (schedule.isLoading) return <section>Loading daily schedule…</section>;
  if (schedule.isError) return <section className="text-accent">{(schedule.error as Error).message}</section>;
  return <section className="space-y-3 border border-rule p-6">
    <h2 className="font-serif text-xl">Daily preparation schedule</h2>
    <p className="text-sm text-muted">Selected jobs become resume packets for your review. Worker configuration: {schedule.data?.worker_configured_enabled?"enabled":"disabled"}; local worker: {schedule.data?.worker_liveness}.</p>
    <fieldset disabled={save.isPending} className="space-y-3" onChange={()=>save.reset()}>
    <label className="block"><input type="checkbox" checked={enabled} onChange={e=>setEnabled(e.target.checked)} /> Enable daily preparation</label>
    <div className="flex gap-3">
      <label>Hour (IST) <input aria-label="Schedule hour IST" type="number" min={0} max={23} value={hour} onChange={e=>setHour(Number(e.target.value))} className="w-16 border border-rule" /></label>
      <label>Minute <input aria-label="Schedule minute IST" type="number" min={0} max={59} value={minute} onChange={e=>setMinute(Number(e.target.value))} className="w-16 border border-rule" /></label>
    </div>
    <label className="block">Search query <input aria-label="Daily search query" maxLength={200} value={query} onChange={e=>setQuery(e.target.value)} className="border-b border-rule w-full" /></label>
    {(["greenhouse","ashby","lever","remotive","linkedin"] as const).map(source=><label key={source} className="block"><input type="checkbox" checked={sources.includes(source)} onChange={e=>setSources(e.target.checked?[...sources,source]:sources.filter(value=>value!==source))} /> {source}</label>)}
    <label className="block">Packet limit <input aria-label="Daily packet limit" type="number" min={1} max={20} value={limit} onChange={e=>setLimit(Number(e.target.value))} className="w-16 border border-rule" /></label>
    <label className="block"><input type="checkbox" checked={email} onChange={e=>setEmail(e.target.checked)} /> Sync connected email</label>
    <button disabled={save.isPending||!schedule.data} className="border border-ink px-4 py-2 disabled:opacity-40" onClick={()=>save.mutate({daily_enabled:enabled,daily_hour_ist:hour,daily_minute_ist:minute,daily_query:query||null,daily_sources:sources,daily_prepare_limit:limit,daily_email_sync:email},{onSuccess:data=>setQuery(data.daily_query??"")})}>{save.isPending?"Saving…":"Save schedule"}</button>
    </fieldset>
    {save.isError&&<p className="text-accent">{(save.error as Error).message}</p>}
    {save.isSuccess&&<p>Schedule saved.</p>}
    <h3 className="font-serif">Daily run history</h3>
    {runs.isError&&<p className="text-accent">{(runs.error as Error).message}</p>}
    {runs.data?.length===0&&<p className="text-sm text-muted">No daily runs recorded.</p>}
    {runs.data?.map(run=><p key={run.id} className="text-sm">{run.date_ist} · {run.state} · {run.phase} · {Object.entries(run.summary).map(([key,value])=>`${key}: ${value}`).join(" · ")}{run.error?` · ${run.error}`:""}</p>)}
  </section>;
}
