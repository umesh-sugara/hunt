"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useMe } from "../../../lib/auth";
import { useDigest } from "../../../lib/reflections";

export default function ReflectionsPage() {
  const { data: user, isLoading } = useMe();
  const { data: digest, isLoading: digestLoading, refetch, isFetching } = useDigest();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Reflections</h1>
        <button onClick={() => router.push("/dashboard")} className="text-sm underline text-muted">← Dashboard</button>
      </header>

      {digestLoading && <p className="text-muted">Generating digest…</p>}

      {digest && (
        <>
          <section className="space-y-3">
            <h2 className="font-serif text-2xl">{digest.headline}</h2>
            <p className="text-muted text-sm">Generated {new Date(digest.generated_at).toLocaleString()}</p>
          </section>

          <section className="space-y-4">
            <h3 className="text-sm uppercase tracking-[0.2em] text-muted">Insights</h3>
            <ul className="space-y-3">
              {digest.insights.map((s, i) => <li key={i} className="border-l-2 border-rule pl-4">{s}</li>)}
            </ul>
          </section>

          <section className="border border-rule p-6">
            <h3 className="text-sm uppercase tracking-[0.2em] text-muted mb-2">Next-week focus</h3>
            <p className="font-serif text-lg">{digest.next_focus}</p>
          </section>

          <section className="grid grid-cols-2 gap-6">
            <Stat label="Total jobs" value={digest.stats.total_jobs} />
            <Stat label="Response rate" value={`${(digest.stats.response_rate * 100).toFixed(0)}%`} />
            <Stat label="Interviews" value={digest.stats.interview_count} />
            <Stat label="Offers" value={digest.stats.offer_count} />
            <Stat label="Rejections" value={digest.stats.rejection_count} />
            <Stat label="Ghosted (>14d)" value={digest.stats.ghost_count} />
          </section>

          <section className="border border-rule p-6">
            <h3 className="text-sm uppercase tracking-[0.2em] text-muted mb-2">Suggested thresholds</h3>
            <p>Match: <strong>{digest.threshold_suggestion.match_threshold.toFixed(2)}</strong> · Legitimacy: <strong>{digest.threshold_suggestion.legitimacy_threshold.toFixed(2)}</strong></p>
            {digest.threshold_suggestion.notes.length > 0 && (
              <ul className="mt-3 space-y-2 text-sm text-muted">
                {digest.threshold_suggestion.notes.map((n, i) => <li key={i}>· {n}</li>)}
              </ul>
            )}
          </section>

          <button onClick={() => refetch()} disabled={isFetching} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40">
            {isFetching ? "Regenerating…" : "Regenerate digest"}
          </button>
        </>
      )}
    </main>
  );
}

function Stat({ label, value }: { label: string; value: number | string }) {
  return (
    <div>
      <div className="text-xs uppercase tracking-wider text-muted">{label}</div>
      <div className="font-serif text-3xl mt-1">{value}</div>
    </div>
  );
}
