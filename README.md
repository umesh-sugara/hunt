# HUNT — Autonomous Job Hunting Platform

End-to-end agentic platform that ingests your profile, hunts jobs across reputed portals, applies with tailored resumes, monitors email for interview invites, and coaches you through interview prep.

## Quickstart

```bash
cp .env.example .env  # then fill in MONGODB_URI and ANTHROPIC_API_KEY
docker compose up --build
# Backend: http://localhost:8000  Frontend: http://localhost:3000
```

See `docs/superpowers/specs/` for design and `docs/superpowers/plans/` for implementation plans.
