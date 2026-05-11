"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useLogout, useMe } from "../../../lib/auth";
import { usePersona } from "../../../lib/persona";
import { useConnectEmail, useEmailStatus, useSyncEmail } from "../../../lib/email";
import { useKillSwitch, useRateLimits } from "../../../lib/submit";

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

      {hasPersona && (
        <EmailTile />
      )}

      {hasPersona && (
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Reflections</h2>
          <p className="text-muted mt-2">What HUNT learned about your hunt.</p>
          <button onClick={() => router.push("/reflections")} className="mt-4 border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition">Open reflections</button>
        </section>
      )}

      {hasPersona && (
        <SubmitTile />
      )}

      {hasPersona && (
        <section className="border border-rule p-6">
          <h2 className="font-serif text-2xl">Cockpit</h2>
          <p className="text-muted mt-2">Live activity feed of every agent action.</p>
          <button onClick={() => router.push("/cockpit")} className="mt-4 border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition">Open cockpit</button>
        </section>
      )}
    </main>
  );
}

function SubmitTile() {
  const router = useRouter();
  const { data: rateLimits } = useRateLimits();
  const { data: kill } = useKillSwitch();

  const totalUsed = (rateLimits ?? []).reduce((acc, r) => acc + r.used, 0);
  const totalCap = (rateLimits ?? []).reduce((acc, r) => acc + r.cap, 0);

  return (
    <section className="border border-rule p-6">
      <h2 className="font-serif text-2xl">Daily submit</h2>
      <p className="text-muted mt-2">
        Autonomous applications across 5 platforms.
        Today: <span className="text-ink">{totalUsed}/{totalCap}</span>
        {kill?.enabled && <span className="text-accent"> · halted</span>}
      </p>
      <button
        onClick={() => router.push("/submit")}
        className="mt-4 border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition"
      >
        Open submit
      </button>
    </section>
  );
}

function EmailTile() {
  const router = useRouter();
  const { data: status } = useEmailStatus();
  const connect = useConnectEmail();
  const sync = useSyncEmail();

  return (
    <section className="border border-rule p-6">
      <h2 className="font-serif text-2xl">Email & Interviews</h2>
      {status?.connected ? (
        <>
          <p className="text-muted mt-2">Connected as <span className="text-ink">{status.email}</span></p>
          <p className="text-muted text-sm">Last synced: {status.last_synced_at ? new Date(status.last_synced_at).toLocaleString() : "never"}</p>
          <div className="mt-4 flex gap-3">
            <button onClick={() => sync.mutate()} disabled={sync.isPending} className="border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition disabled:opacity-40">
              {sync.isPending ? "Syncing…" : "Sync now"}
            </button>
            <button onClick={() => router.push("/interviews")} className="border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition">
              View interviews
            </button>
          </div>
          {sync.data && <p className="text-sm text-muted mt-3">+{sync.data.new} new · {sync.data.invites} interview invites</p>}
        </>
      ) : (
        <>
          <p className="text-muted mt-2">Connect Gmail so HUNT can spot interview invites and rejections.</p>
          <button
            onClick={async () => {
              try {
                const { authorize_url } = await connect.mutateAsync();
                window.location.href = authorize_url;
              } catch (e) {
                alert((e as Error).message);
              }
            }}
            disabled={connect.isPending}
            className="mt-4 border border-ink px-4 py-2 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            {connect.isPending ? "…" : "Connect Gmail"}
          </button>
        </>
      )}
    </section>
  );
}
