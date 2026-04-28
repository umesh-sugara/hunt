"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useMe } from "../../../../lib/auth";
import { useReflect, useStartCoach, useSubmitAnswer, type CoachSession } from "../../../../lib/coach";

export default function CoachPage() {
  const { jobId } = useParams<{ jobId: string }>();
  const { data: user, isLoading } = useMe();
  const router = useRouter();
  const start = useStartCoach();
  const [session, setSession] = useState<CoachSession | null>(null);
  const [currentQ, setCurrentQ] = useState(0);
  const [answer, setAnswer] = useState("");
  const submit = useSubmitAnswer(session?.id ?? "");
  const reflect = useReflect(session?.id ?? "");
  const [reflectMode, setReflectMode] = useState(false);
  const [actualQs, setActualQs] = useState("");
  const [rating, setRating] = useState(4);
  const [notes, setNotes] = useState("");

  useEffect(() => {
    if (!isLoading && !user) router.replace("/auth");
  }, [user, isLoading, router]);

  async function begin() {
    try {
      const s = await start.mutateAsync(jobId);
      setSession(s);
    } catch (e) { alert((e as Error).message); }
  }

  async function next() {
    if (!session || !answer.trim()) return;
    const q = session.questions[currentQ];
    try {
      const updated = await submit.mutateAsync({ question_id: q.id, answer_text: answer });
      setSession(updated);
      setAnswer("");
      if (currentQ + 1 < session.questions.length) setCurrentQ((i) => i + 1);
      else setReflectMode(true);
    } catch (e) { alert((e as Error).message); }
  }

  if (isLoading || !user) return <main className="min-h-screen flex items-center justify-center text-muted">Loading…</main>;

  if (!session) {
    return (
      <main className="min-h-screen p-10 max-w-measure mx-auto space-y-8">
        <header className="border-b border-rule pb-4">
          <h1 className="font-serif text-3xl">Interview Coach</h1>
          <p className="text-muted mt-2">Generate a 30-question prep bank tailored to this job + your persona.</p>
        </header>
        <button onClick={begin} disabled={start.isPending} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40">
          {start.isPending ? "Generating…" : "Start coaching session"}
        </button>
      </main>
    );
  }

  if (reflectMode || session.completed_at) {
    return (
      <main className="min-h-screen p-10 max-w-measure mx-auto space-y-8">
        <header className="border-b border-rule pb-4">
          <h1 className="font-serif text-3xl">Post-Interview Reflection</h1>
        </header>
        {!session.completed_at ? (
          <div className="space-y-4">
            <label className="block">
              <span className="text-sm text-muted">Questions actually asked (one per line)</span>
              <textarea value={actualQs} onChange={(e) => setActualQs(e.target.value)} className="mt-1 w-full h-32 border border-rule p-2 bg-transparent" />
            </label>
            <label className="block">
              <span className="text-sm text-muted">How did it feel? 1-5</span>
              <input type="number" min={1} max={5} value={rating} onChange={(e) => setRating(parseInt(e.target.value))} className="ml-2 border-b border-rule bg-transparent w-16" />
            </label>
            <label className="block">
              <span className="text-sm text-muted">Notes</span>
              <textarea value={notes} onChange={(e) => setNotes(e.target.value)} className="mt-1 w-full h-24 border border-rule p-2 bg-transparent" />
            </label>
            <button
              onClick={async () => {
                try {
                  const updated = await reflect.mutateAsync({
                    actual_questions_asked: actualQs.split("\n").map((x) => x.trim()).filter(Boolean),
                    user_rating: rating,
                    user_notes: notes || null,
                  });
                  setSession(updated);
                } catch (e) { alert((e as Error).message); }
              }}
              disabled={reflect.isPending}
              className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
            >
              {reflect.isPending ? "Saving…" : "Save reflection"}
            </button>
          </div>
        ) : (
          <p className="text-muted">Reflection saved. Thank you.</p>
        )}
        <button onClick={() => router.push("/jobs")} className="text-sm underline text-muted">← Back to jobs</button>
      </main>
    );
  }

  const q = session.questions[currentQ];
  const lastTurn = session.turns[session.turns.length - 1];

  return (
    <main className="min-h-screen p-10 max-w-measure mx-auto space-y-8">
      <header className="border-b border-rule pb-4 flex items-baseline justify-between">
        <h1 className="font-serif text-3xl">Coach</h1>
        <span className="text-sm text-muted">Question {currentQ + 1} / {session.questions.length}</span>
      </header>

      <section>
        <p className="text-xs uppercase tracking-wider text-muted">{q.category.replace("_", " ")}</p>
        <p className="font-serif text-xl mt-2">{q.text}</p>
        {q.rationale && <p className="text-xs text-muted mt-2 italic">{q.rationale}</p>}
      </section>

      <textarea
        value={answer}
        onChange={(e) => setAnswer(e.target.value)}
        placeholder="Your answer…"
        className="w-full h-48 border border-rule p-3 bg-transparent text-sm"
      />

      <div className="flex justify-between items-center">
        <button onClick={() => setReflectMode(true)} className="text-sm underline text-muted">Skip to reflection</button>
        <button onClick={next} disabled={!answer.trim() || submit.isPending} className="border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40">
          {submit.isPending ? "Scoring…" : "Submit & next"}
        </button>
      </div>

      {lastTurn?.score && (
        <section className="border border-rule p-4 text-sm space-y-2">
          <div className="text-xs uppercase tracking-wider text-muted">Last answer score</div>
          <div>Overall: <strong>{lastTurn.score.overall.toFixed(1)}</strong> · Depth {lastTurn.score.depth.toFixed(1)} · Clarity {lastTurn.score.clarity.toFixed(1)}</div>
          {lastTurn.score.strengths.length > 0 && (
            <div><span className="text-muted">Strengths:</span> {lastTurn.score.strengths.join(", ")}</div>
          )}
          {lastTurn.score.suggestions.length > 0 && (
            <div><span className="text-muted">Suggestions:</span> {lastTurn.score.suggestions.join(", ")}</div>
          )}
        </section>
      )}
    </main>
  );
}
