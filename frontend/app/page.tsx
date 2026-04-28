import Link from "next/link";

export default function LandingPage() {
  return (
    <main className="min-h-screen flex items-center justify-center px-6">
      <div className="max-w-measure text-center space-y-8">
        <p className="text-sm uppercase tracking-[0.2em] text-muted">HUNT</p>
        <h1 className="font-serif text-5xl md:text-6xl leading-[1.05]">Your AI workforce for the job hunt.</h1>
        <p className="text-muted text-lg">Ingest your profile, let agents discover, vet, tailor, apply, and coach. You focus on interviews.</p>
        <Link href="/auth" className="inline-block border border-ink px-6 py-3 hover:bg-ink hover:text-paper transition">
          Sign in or create account
        </Link>
      </div>
    </main>
  );
}
