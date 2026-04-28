"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useMe } from "../../../lib/auth";
import { usePersona } from "../../../lib/persona";

export default function PersonaPage() {
  const { data: user, isLoading: authLoading } = useMe();
  const router = useRouter();
  const { data: persona, isLoading } = usePersona();

  useEffect(() => {
    if (!authLoading && !user) router.replace("/auth");
  }, [user, authLoading, router]);

  if (authLoading || isLoading || !user) {
    return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;
  }

  if (!persona || !persona.full_name) {
    return (
      <main className="min-h-screen p-10 max-w-measure mx-auto space-y-6">
        <h1 className="font-serif text-3xl">No persona yet</h1>
        <p className="text-muted">Run onboarding to build your persona graph.</p>
        <button onClick={() => router.push("/onboard")} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">Start onboarding</button>
      </main>
    );
  }

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="border-b border-rule pb-6">
        <h1 className="font-serif text-4xl">{persona.full_name}</h1>
        {persona.headline && <p className="text-muted text-lg mt-2">{persona.headline}</p>}
        {persona.location && <p className="text-sm text-muted mt-1">{persona.location}</p>}
      </header>

      {persona.summary && (
        <section>
          <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Summary</h2>
          <p>{persona.summary}</p>
        </section>
      )}

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Skills ({persona.skills.length})</h2>
        <div className="flex flex-wrap gap-2">
          {persona.skills.map((s) => (
            <span key={s.name} className="border border-rule px-3 py-1 text-sm">{s.name}</span>
          ))}
        </div>
      </section>

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Experience ({persona.experiences.length})</h2>
        <div className="space-y-6">
          {persona.experiences.map((e, i) => (
            <div key={i}>
              <div className="font-serif text-lg">{e.title}</div>
              <div className="text-muted">{e.company} · {e.start_date} → {e.end_date ?? "Present"}</div>
              {e.description && <p className="mt-1 text-sm">{e.description}</p>}
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Projects ({persona.projects.length})</h2>
        <div className="space-y-4">
          {persona.projects.map((p, i) => (
            <div key={i}>
              <div className="font-serif text-lg">
                {p.url ? <a href={p.url} target="_blank" className="underline">{p.name}</a> : p.name}
                {p.stars != null && <span className="ml-2 text-sm text-muted">★ {p.stars}</span>}
              </div>
              {p.description && <p className="text-sm">{p.description}</p>}
              {p.primary_language && <p className="text-xs text-muted mt-1">{p.primary_language}</p>}
            </div>
          ))}
        </div>
      </section>

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-3">Education</h2>
        <div className="space-y-2">
          {persona.educations.map((e, i) => (
            <div key={i} className="font-serif">{e.degree} · {e.institution}</div>
          ))}
        </div>
      </section>
    </main>
  );
}
