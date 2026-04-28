"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useLogout, useMe } from "../../../lib/auth";
import { usePersona } from "../../../lib/persona";

export default function DashboardPage() {
  const { data: user, isLoading } = useMe();
  const { data: persona } = usePersona();
  const logout = useLogout();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  const hasPersona = !!persona?.full_name;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-10">
      <header className="flex items-baseline justify-between border-b border-rule pb-4">
        <h1 className="font-serif text-3xl">Dashboard</h1>
        <button onClick={() => logout.mutate()} className="text-sm underline text-muted hover:text-ink">Log out</button>
      </header>
      <p className="text-muted">Signed in as <span className="text-ink">{user.email}</span></p>

      {!hasPersona && (
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Build your persona</h2>
          <p className="text-muted mt-2">Upload your resume, link GitHub, paste a LinkedIn export. Two minutes.</p>
          <button onClick={() => router.push("/onboard")} className="mt-4 border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">Start onboarding</button>
        </section>
      )}

      {hasPersona && (
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Your persona</h2>
          <p className="text-muted mt-2">{persona.skills.length} skills · {persona.experiences.length} experiences · {persona.projects.length} projects</p>
          <button onClick={() => router.push("/persona")} className="mt-4 border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">View persona</button>
        </section>
      )}

      {hasPersona && (
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Jobs</h2>
          <p className="text-muted mt-2">Discover remote jobs ranked by fit + legitimacy.</p>
          <button onClick={() => router.push("/jobs")} className="mt-4 border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">Open jobs</button>
        </section>
      )}
    </main>
  );
}
