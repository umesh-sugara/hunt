"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";
import { useLogout, useMe } from "../../../lib/auth";

export default function DashboardPage() {
  const { data: user, isLoading } = useMe();
  const logout = useLogout();
  const router = useRouter();

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-8">
      <header className="flex items-baseline justify-between border-b border-rule pb-4">
        <h1 className="font-serif text-3xl">Dashboard</h1>
        <button onClick={() => logout.mutate()} className="text-sm underline text-muted hover:text-ink">Log out</button>
      </header>
      <p className="text-muted">Signed in as <span className="text-ink">{user.email}</span></p>
      <p className="text-muted">Persona graph + hunt loop ship in the next sub-project.</p>
    </main>
  );
}
