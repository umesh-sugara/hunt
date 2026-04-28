"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useMe } from "../../../lib/auth";
import { useIngestUrl, useJobs, useTriggerHunt } from "../../../lib/jobs";

export default function JobsPage() {
  const { data: user, isLoading } = useMe();
  const router = useRouter();
  const [query, setQuery] = useState("");
  const [pasteUrl, setPasteUrl] = useState("");
  const { data: jobs, isLoading: jobsLoading } = useJobs({ limit: 50 });
  const trigger = useTriggerHunt();
  const ingestUrl = useIngestUrl();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Jobs</h1>
        <button onClick={() => router.push("/dashboard")} className="text-sm underline text-muted">← Dashboard</button>
      </header>

      <section className="space-y-4 border border-rule p-6">
        <h2 className="font-serif text-xl">Hunt remote jobs</h2>
        <div className="flex gap-3">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="search query (e.g. python backend)"
            className="flex-1 border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
          />
          <button
            onClick={() => trigger.mutate({ query: query || undefined })}
            disabled={trigger.isPending}
            className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            {trigger.isPending ? "Hunting…" : "Hunt"}
          </button>
        </div>
        {trigger.isError && <p className="text-accent text-sm">{(trigger.error as Error).message}</p>}
      </section>

      <section className="space-y-4 border border-rule p-6">
        <h2 className="font-serif text-xl">Ingest a job URL</h2>
        <div className="flex gap-3">
          <input
            value={pasteUrl}
            onChange={(e) => setPasteUrl(e.target.value)}
            placeholder="https://… any careers page"
            className="flex-1 border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
          />
          <button
            onClick={() => ingestUrl.mutate(pasteUrl)}
            disabled={!pasteUrl || ingestUrl.isPending}
            className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            {ingestUrl.isPending ? "Fetching…" : "Add"}
          </button>
        </div>
        {ingestUrl.isError && <p className="text-accent text-sm">{(ingestUrl.error as Error).message}</p>}
      </section>

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-4">Shortlist</h2>
        {jobsLoading && <p className="text-muted">Loading…</p>}
        {!jobsLoading && (!jobs || jobs.length === 0) && (
          <p className="text-muted">No jobs yet. Click Hunt to discover some.</p>
        )}
        <div className="space-y-6">
          {jobs?.map((j) => (
            <article key={j.id} className="border-b border-rule pb-6">
              <div className="flex items-baseline justify-between">
                <h3 className="font-serif text-xl">
                  <a href={j.url} target="_blank" className="hover:underline">{j.title}</a>
                </h3>
                <span className="text-xs uppercase tracking-wider text-muted">
                  fit {(j.match_score * 100).toFixed(0)}% · legit {(j.legitimacy_score * 100).toFixed(0)}%
                </span>
              </div>
              <p className="text-muted mt-1">
                {j.company}{j.location ? ` · ${j.location}` : ""}{j.remote ? " · Remote" : ""}
                {j.salary_min ? ` · $${(j.salary_min / 1000).toFixed(0)}k${j.salary_max ? `–$${(j.salary_max / 1000).toFixed(0)}k` : "+"}` : ""}
              </p>
              <p className="mt-3 text-sm line-clamp-3">{j.description.slice(0, 280)}{j.description.length > 280 ? "…" : ""}</p>
            </article>
          ))}
        </div>
      </section>
    </main>
  );
}
