"""Top-50 seed companies that should never receive an auto-submitted application.

Rationale: bot-detection on these companies is the sharpest in the industry.
A detected auto-application typically results in *permanent* blacklisting of the
applicant from that company — including for future manual applications.

These companies should be reached only via a warm-DM path (SP-13 T3), never via
T1/T2 auto-submit.
"""
from __future__ import annotations

_REASON = "top-1 ToS-fragile: detection = permanent blacklist"


# Each entry is the display name. Normalization is done at lookup time.
SEED_COMPANIES: tuple[str, ...] = (
    # FAANG + adjacent
    "Meta",
    "Facebook",
    "Instagram",
    "WhatsApp",
    "Apple",
    "Amazon",
    "AWS",
    "Netflix",
    "Google",
    "Alphabet",
    "DeepMind",
    "Waymo",
    "YouTube",
    # Frontier AI labs
    "Anthropic",
    "OpenAI",
    "Mistral",
    "Mistral AI",
    "Cohere",
    "Hugging Face",
    "HuggingFace",
    "Inflection",
    "Inflection AI",
    "xAI",
    "Character AI",
    "Character.AI",
    "Adept",
    "Adept AI",
    # Tier-1 fintech
    "Stripe",
    "Plaid",
    "Brex",
    "Ramp",
    # Tier-1 dev tools / SaaS
    "GitHub",
    "Vercel",
    "Linear",
    "Notion",
    "Figma",
    "Loom",
    "Retool",
    "Supabase",
    "Replit",
    # Tier-1 cloud / infra
    "Microsoft",
    "Databricks",
    "Snowflake",
    "MongoDB",
    "Confluent",
    # Indian tier-1
    "Razorpay",
    "CRED",
    "Cred",
    "Postman",
    "Hasura",
    "Atlan",
    # Other high-bar
    "Tesla",
    "SpaceX",
    "Palantir",
)


def seed_reason() -> str:
    return _REASON
