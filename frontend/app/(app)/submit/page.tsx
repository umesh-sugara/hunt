"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useMe } from "../../../lib/auth";
import {
  useAddBlacklist,
  useApplications,
  useBlacklist,
  useDeleteBlacklist,
  useKillSwitch,
  useRateLimits,
  useSetKillSwitch,
  useTriggerRun,
} from "../../../lib/submit";

export default function SubmitPage() {
  const { data: user, isLoading } = useMe();
  const router = useRouter();
  const { data: applications } = useApplications();
  const { data: rateLimits } = useRateLimits();
  const { data: kill } = useKillSwitch();
  const { data: blacklist } = useBlacklist();
  const trigger = useTriggerRun();
  const setKill = useSetKillSwitch();
  const addBl = useAddBlacklist();
  const delBl = useDeleteBlacklist();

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
      const completed = summary.mode === "form_fill_only" ? summary.prepared : summary.submitted;
      const verb = summary.mode === "form_fill_only" ? "Prepared" : "Submitted";
      setLastSummary(
        `${verb} ${completed}/${summary.candidates_considered} (mode: ${summary.mode}) · ` +
        `skipped: bl=${summary.skipped_blacklist} hours=${summary.skipped_active_hours} ` +
        `cap=${summary.skipped_rate_limit} critic=${summary.skipped_critic} ` +
        `no_submitter=${summary.skipped_no_submitter} · failed=${summary.failed}` +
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
          Mode is set via the <code className="text-ink">SUBMIT_MODE</code> env var on
          the backend. Default: <span className="text-ink">form_fill_only</span> — fills
          forms in a visible browser, highlights the Submit button, and you click it
          yourself (ToS-safe). Opt-in <span className="text-ink">auto_submit</span> mode
          clicks Submit for you (violates platform ToS — use at your own risk).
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
          <code className="mx-1 text-ink">data/STOP</code> on the backend host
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
                  {a.status}
                  {a.skip_reason && (
                    <span className="ml-2 text-xs text-muted">({a.skip_reason})</span>
                  )}
                </td>
                <td className="py-2">
                  {a.confirmation_url ? (
                    <a href={a.confirmation_url} target="_blank" className="underline">
                      view
                    </a>
                  ) : (
                    <span className="text-muted">{a.error ?? "—"}</span>
                  )}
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
