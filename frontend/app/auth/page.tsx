"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useLogin, useSignup } from "../../lib/auth";

type Mode = "signin" | "signup";

export default function AuthPage() {
  const [mode, setMode] = useState<Mode>("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const router = useRouter();
  const login = useLogin();
  const signup = useSignup();

  const isPending = login.isPending || signup.isPending;

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      if (mode === "signin") await login.mutateAsync({ email, password });
      else await signup.mutateAsync({ email, password });
      router.push("/dashboard");
    } catch (err) {
      setError((err as Error).message || "Something went wrong");
    }
  }

  return (
    <main className="min-h-screen flex items-center justify-center px-6">
      <div className="w-full max-w-md space-y-10">
        <div className="text-center space-y-2">
          <p className="text-sm uppercase tracking-[0.2em] text-muted">HUNT</p>
          <h1 className="font-serif text-4xl">Your AI workforce.</h1>
        </div>

        <form onSubmit={onSubmit} className="space-y-4">
          <label className="block">
            <span className="text-sm text-muted">Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1 w-full border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
            />
          </label>
          <label className="block">
            <span className="text-sm text-muted">Password</span>
            <input
              type="password"
              required
              minLength={mode === "signup" ? 8 : 1}
              autoComplete={mode === "signin" ? "current-password" : "new-password"}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full border-b border-rule bg-transparent py-2 outline-none focus:border-ink"
            />
          </label>

          {error && <p className="text-sm text-accent">{error}</p>}

          <button
            type="submit"
            disabled={isPending}
            className="w-full border border-ink py-3 hover:bg-ink hover:text-paper transition disabled:opacity-40"
          >
            {isPending ? "..." : mode === "signin" ? "Continue" : "Create account"}
          </button>
        </form>

        <p className="text-sm text-muted text-center">
          {mode === "signin" ? "New here? " : "Already have an account? "}
          <button
            type="button"
            onClick={() => { setMode(mode === "signin" ? "signup" : "signin"); setError(null); }}
            className="underline hover:text-ink"
          >
            {mode === "signin" ? "Create account" : "Sign in"}
          </button>
        </p>
      </div>
    </main>
  );
}
