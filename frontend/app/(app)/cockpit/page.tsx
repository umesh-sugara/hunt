"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo } from "react";
import { useMe } from "../../../lib/auth";
import { useEventHistory, useEventStream, type AgentEvent } from "../../../lib/cockpit";

const AGENT_COLORS: Record<string, string> = {
  hunter: "oklch(58% 0.13 210)",
  tailor: "oklch(58% 0.13 60)",
  critic: "oklch(58% 0.13 20)",
  email: "oklch(58% 0.13 290)",
  coach: "oklch(58% 0.13 140)",
  reflect: "oklch(58% 0.13 320)",
};

export default function CockpitPage() {
  const { data: user, isLoading } = useMe();
  const router = useRouter();
  const { data: history } = useEventHistory();
  const live = useEventStream();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  const events = useMemo<AgentEvent[]>(() => {
    const byId = new Map<string, AgentEvent>();
    for (const e of live) byId.set(e.id, e);
    for (const e of history ?? []) if (!byId.has(e.id)) byId.set(e.id, e);
    return Array.from(byId.values()).sort(
      (a, b) => new Date(b.occurred_at).getTime() - new Date(a.occurred_at).getTime()
    );
  }, [live, history]);

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const e of events) c[e.agent] = (c[e.agent] || 0) + 1;
    return c;
  }, [events]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-6xl mx-auto space-y-8">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <div>
          <p className="text-sm uppercase tracking-[0.2em] text-muted">Cockpit</p>
          <h1 className="font-serif text-4xl mt-1">Live agent activity</h1>
        </div>
        <button onClick={() => router.push("/dashboard")} className="text-sm underline text-muted">← Dashboard</button>
      </header>

      <section className="grid grid-cols-6 gap-4">
        {Object.entries(AGENT_COLORS).map(([agent, color]) => (
          <div key={agent} className="border border-rule p-4">
            <div className="text-xs uppercase tracking-wider text-muted">{agent}</div>
            <div className="font-serif text-3xl mt-1" style={{ color }}>
              {counts[agent] || 0}
            </div>
          </div>
        ))}
      </section>

      <section>
        <h2 className="text-sm uppercase tracking-[0.2em] text-muted mb-4">Event stream</h2>
        {events.length === 0 && (
          <p className="text-muted">No events yet. Trigger a hunt or tailor a job to see activity.</p>
        )}
        <ul className="divide-y divide-[var(--rule)]">
          {events.map((e) => (
            <li key={e.id} className="py-3 flex items-start gap-4">
              <span className="text-xs text-muted w-32 shrink-0 mt-1">
                {new Date(e.occurred_at).toLocaleTimeString()}
              </span>
              <span
                className="text-xs uppercase tracking-wider w-20 shrink-0 mt-1"
                style={{ color: AGENT_COLORS[e.agent] || "inherit" }}
              >
                {e.agent}
              </span>
              <div className="flex-1">
                <p className={
                  e.severity === "block" ? "text-accent" :
                  e.severity === "warn" ? "text-muted" : ""
                }>{e.summary}</p>
                <p className="text-xs text-muted mt-0.5">{e.kind}</p>
              </div>
            </li>
          ))}
        </ul>
      </section>
    </main>
  );
}
