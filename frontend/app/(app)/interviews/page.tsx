"use client";

import { useRouter } from "next/navigation";
import Link from "next/link";
import { useEffect } from "react";
import { useMe } from "../../../lib/auth";
import { useInterviews } from "../../../lib/email";

export default function InterviewsPage() {
  const { data: user, isLoading } = useMe();
  const { data: items, isLoading: itemsLoading } = useInterviews();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Interviews</h1>
        <button onClick={() => router.push("/dashboard")} className="text-sm underline text-muted">← Dashboard</button>
      </header>
      {itemsLoading && <p className="text-muted">Loading…</p>}
      {!itemsLoading && (!items || items.length === 0) && (
        <p className="text-muted">No interviews detected yet. Sync your email to find any.</p>
      )}
      <div className="space-y-6">
        {items?.map((i) => (
          <article key={i.id} className="border-b border-rule pb-6">
            <h3 className="font-serif text-xl">{i.company}</h3>
            <p className="text-muted">{i.role}</p>
            <p className="text-sm mt-1">
              {i.scheduled_at ? new Date(i.scheduled_at).toLocaleString() : "Time TBD"} · {i.format ?? "format unknown"}
            </p>
            {i.job_id ? (
              <Link href={`/coach/${encodeURIComponent(i.job_id)}`} className="block text-sm underline mt-2">
                Prepare for interview
              </Link>
            ) : (
              <p className="text-sm text-muted mt-2">This interview is not linked to a saved job. Match the role before starting preparation.</p>
            )}
            {i.link && <a href={i.link} target="_blank" className="text-sm underline mt-2 inline-block">Join link</a>}
          </article>
        ))}
      </div>
    </main>
  );
}
