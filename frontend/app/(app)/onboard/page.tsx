"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useIngestGitHub, useIngestLinkedIn, useIngestResume } from "../../../lib/persona";
import { useMe } from "../../../lib/auth";

type Step = "intro" | "resume" | "github" | "linkedin" | "done";

export default function OnboardPage() {
  const { data: user, isLoading } = useMe();
  const router = useRouter();
  const [step, setStep] = useState<Step>("intro");
  const [error, setError] = useState<string | null>(null);

  const ingestResume = useIngestResume();
  const ingestGitHub = useIngestGitHub();
  const ingestLinkedIn = useIngestLinkedIn();

  if (!isLoading && !user) {
    router.replace("/auth");
    return null;
  }

  return (
    <main className="min-h-screen px-6 py-16 max-w-measure mx-auto">
      <header className="mb-12">
        <p className="text-sm uppercase tracking-[0.2em] text-muted">Onboarding</p>
        <h1 className="font-serif text-4xl mt-2">Tell us about you.</h1>
        <p className="text-muted mt-2">Three sources. Two minutes. The agents take it from there.</p>
      </header>

      {error && <p className="text-accent mb-6">{error}</p>}

      {step === "intro" && (
        <section className="space-y-6">
          <p>Your data stays on this machine. We build a private graph from your resume, GitHub, and LinkedIn — used only to match you to jobs.</p>
          <button onClick={() => setStep("resume")} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">Begin</button>
        </section>
      )}

      {step === "resume" && (
        <section className="space-y-6">
          <h2 className="font-serif text-2xl">Step 1 — Resume</h2>
          <p className="text-muted">Upload a PDF or text resume. We extract structured data with Claude.</p>
          <input
            type="file"
            accept="application/pdf,text/plain"
            onChange={async (e) => {
              const f = e.target.files?.[0];
              if (!f) return;
              setError(null);
              try {
                await ingestResume.mutateAsync(f);
                setStep("github");
              } catch (err) {
                setError((err as Error).message || "Resume parse failed");
              }
            }}
            className="block"
          />
          <div className="flex justify-between text-sm text-muted pt-4">
            <button onClick={() => setStep("intro")}>← Back</button>
            <button onClick={() => setStep("github")} className="underline">Skip</button>
          </div>
        </section>
      )}

      {step === "github" && (
        <GitHubStep
          onSubmit={async (username) => {
            setError(null);
            try {
              await ingestGitHub.mutateAsync({ username });
              setStep("linkedin");
            } catch (err) {
              setError((err as Error).message || "GitHub fetch failed");
            }
          }}
          onSkip={() => setStep("linkedin")}
          onBack={() => setStep("resume")}
        />
      )}

      {step === "linkedin" && (
        <LinkedInStep
          onSubmit={async (raw) => {
            setError(null);
            try {
              await ingestLinkedIn.mutateAsync(raw);
              setStep("done");
            } catch (err) {
              setError((err as Error).message || "LinkedIn import failed");
            }
          }}
          onSkip={() => setStep("done")}
          onBack={() => setStep("github")}
        />
      )}

      {step === "done" && (
        <section className="space-y-6">
          <h2 className="font-serif text-2xl">All set.</h2>
          <p className="text-muted">Your persona graph is built. The agents start hunting once SP-2 ships.</p>
          <button onClick={() => router.push("/persona")} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">View persona</button>
        </section>
      )}
    </main>
  );
}

function GitHubStep({ onSubmit, onSkip, onBack }: { onSubmit: (u: string) => void; onSkip: () => void; onBack: () => void }) {
  const [u, setU] = useState("");
  return (
    <section className="space-y-6">
      <h2 className="font-serif text-2xl">Step 2 — GitHub</h2>
      <p className="text-muted">Your username only. We pull non-fork, non-archived repos.</p>
      <input value={u} onChange={(e) => setU(e.target.value)} placeholder="github username" className="w-full border-b border-rule bg-transparent py-2 outline-none focus:border-ink" />
      <div className="flex items-center gap-4">
        <button onClick={() => onSubmit(u)} disabled={!u} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40">Continue</button>
        <button onClick={onSkip} className="text-sm underline text-muted">Skip</button>
        <button onClick={onBack} className="text-sm underline text-muted ml-auto">← Back</button>
      </div>
    </section>
  );
}

function LinkedInStep({ onSubmit, onSkip, onBack }: { onSubmit: (raw: unknown) => void; onSkip: () => void; onBack: () => void }) {
  const [text, setText] = useState("");
  const [parseErr, setParseErr] = useState<string | null>(null);
  return (
    <section className="space-y-6">
      <h2 className="font-serif text-2xl">Step 3 — LinkedIn</h2>
      <p className="text-muted">Export your data from LinkedIn (Settings → Get a copy of your data → Profile). Paste the JSON below.</p>
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        placeholder='{"profile": {...}, "positions": [...], ...}'
        className="w-full h-48 border border-rule p-3 font-mono text-xs bg-transparent"
      />
      {parseErr && <p className="text-accent text-sm">{parseErr}</p>}
      <div className="flex items-center gap-4">
        <button
          onClick={() => {
            try {
              onSubmit(JSON.parse(text));
            } catch {
              setParseErr("Not valid JSON");
            }
          }}
          disabled={!text.trim()}
          className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
        >
          Continue
        </button>
        <button onClick={onSkip} className="text-sm underline text-muted">Skip</button>
        <button onClick={onBack} className="text-sm underline text-muted ml-auto">← Back</button>
      </div>
    </section>
  );
}
