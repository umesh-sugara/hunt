"use client";

import { useRouter } from "next/navigation";
import { API_BASE } from "../../../lib/api";
import { useEffect, useState } from "react";
import { useMe } from "../../../lib/auth";
import { useIngestUrl, useJobs, useTriggerHunt, useShortlistJob, type Job } from "../../../lib/jobs";
import { useTailorJob, type TailoredArtifact } from "../../../lib/apply";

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
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-4">Jobs</h2>
        {jobsLoading && <p className="text-muted">Loading…</p>}
        {!jobsLoading && (!jobs || jobs.length === 0) && (
          <p className="text-muted">No jobs yet. Click Hunt to discover some.</p>
        )}
        <div className="space-y-6">
          {jobs?.map((j) => (
            <JobCard key={j.id} job={j} />
          ))}
        </div>
      </section>
    </main>
  );
}

function JobCard({ job }: { job: Job }) {
  const [artifact, setArtifact] = useState<TailoredArtifact | null>(null);
  const tailor = useTailorJob();
  const shortlist = useShortlistJob();
  const router = useRouter();

  return (
    <article className="border-b border-rule pb-6">
      <div className="flex items-baseline justify-between">
        <h3 className="font-serif text-xl">
          <a href={job.url} target="_blank" className="hover:underline">{job.title}</a>
        </h3>
        <span className="text-xs uppercase tracking-wider text-muted">
          fit {(job.match_score * 100).toFixed(0)}% · legit {(job.legitimacy_score * 100).toFixed(0)}%
        </span>
      </div>
      <p className="text-muted mt-1">
        {job.company}{job.location ? ` · ${job.location}` : ""}{job.remote ? " · Remote" : ""}
        {job.salary_min ? ` · $${(job.salary_min / 1000).toFixed(0)}k${job.salary_max ? `–$${(job.salary_max / 1000).toFixed(0)}k` : "+"}` : ""}
      </p>
      <p className="mt-3 text-sm line-clamp-3">{job.description.slice(0, 280)}{job.description.length > 280 ? "…" : ""}</p>

      <div className="mt-4 flex items-center gap-3">
        <span className="text-xs uppercase tracking-wider text-muted">{job.status}</span>
        {job.status === "discovered" && (
          <button
            onClick={() => shortlist.mutate(job.id)}
            disabled={shortlist.isPending}
            className="border border-ink px-4 py-2 text-sm disabled:opacity-40"
          >
            {shortlist.isPending ? "Shortlisting…" : "Shortlist"}
          </button>
        )}
        <button
          onClick={async () => {
            try {
              const a = await tailor.mutateAsync(job.id);
              setArtifact(a);
            } catch (err) {
              alert((err as Error).message);
            }
          }}
          disabled={tailor.isPending}
          className="border border-ink px-4 py-2 text-sm hover:bg-ink hover:text-paper transition disabled:opacity-40"
        >
          {tailor.isPending ? "Tailoring…" : "Tailor resume"}
        </button>
        <button
          onClick={() => router.push(`/coach/${job.id}`)}
          className="border border-ink px-4 py-2 text-sm hover:bg-ink hover:text-paper transition"
        >
          Coach
        </button>
        {artifact && (
          <span className={`text-xs uppercase tracking-wider ${
            artifact.critic_verdict.verdict === "pass" ? "text-ink"
              : artifact.critic_verdict.verdict === "revise" ? "text-muted"
              : "text-accent"
          }`}>
            critic: {artifact.critic_verdict.verdict} ({(artifact.critic_verdict.score * 100).toFixed(0)}%)
          </span>
        )}
      </div>
      {shortlist.isError && <p className="text-accent text-sm mt-2">{(shortlist.error as Error).message}</p>}

      {artifact && (
        <div className="mt-4 border border-rule p-4 space-y-4 text-sm">
          <div>
            <div className="text-xs uppercase tracking-wider text-muted mb-1">Tailored summary</div>
            <p>{artifact.resume.summary}</p>
          </div>
          <div>
            <div className="text-xs uppercase tracking-wider text-muted mb-1">Cover letter</div>
            <p className="whitespace-pre-line">{artifact.cover_letter}</p>
          </div>
          {artifact.critic_verdict.issues.length > 0 && (
            <div>
              <div className="text-xs uppercase tracking-wider text-muted mb-1">Critic notes</div>
              <ul className="list-disc list-inside text-muted">
                {artifact.critic_verdict.issues.map((i, k) => <li key={k}>{i}</li>)}
              </ul>
            </div>
          )}
          {artifact.pdf_url && (
            <a
              href={`${API_BASE}${artifact.pdf_url}`}
              target="_blank"
              className="inline-block border border-ink px-3 py-1 text-xs hover:bg-ink hover:text-paper transition"
            >
              Download resume PDF
            </a>
          )}
        </div>
      )}
    </article>
  );
}
