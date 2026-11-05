# LinkedIn post plan (from 2026-09-28)

Rules: personal work and public knowledge only. No Vidysea code, data, screenshots or internal numbers beyond what is already on the resume. No "I'm looking for a job" posts (quiet search). One post a day on weekdays, 150–250 words, one idea each, ending with a question.

## Weekly rhythm

| Day | Theme | Example first posts |
|---|---|---|
| Mon | Agentic architecture | "Why my agents have a critic before they act": the tailor→judge gate in HUNT |
| Tue | Voice AI | Latency budget of a voice agent: STT → LLM → TTS, where the 800 ms goes (WhisperFlow lessons) |
| Wed | Retrieval | Vectorless RAG (PageIndex) vs hybrid RAG with RRF: when a tree index beats embeddings |
| Thu | Evals and reliability | LLM-as-judge is not free: calibrating a judge on 30 labelled examples |
| Fri | Build log / tools | MCP vs A2A in one picture; or a short WhisperFlow Hinglish decoder-seeding trick |

## First two weeks (drafts to write, Umesh approves before posting)

1. HUNT's LLM-as-judge gate: why every tailored resume gets a critic score before submission.
2. Voice-agent latency: the three places real-time voice breaks (turn-taking, interruptions, TTS start time).
3. Vectorless RAG explained in 5 lines, with when not to use it.
4. MCP in practice: what a good tool description looks like.
5. WhisperFlow: forcing Hinglish output by seeding the decoder.
6. Multi-agent is overused: when one agent with tools beats a crew.
7. Human-in-the-loop gates: the confidence-ramp idea (review first 10, then auto).
8. Reasoning models vs world models (o-series vs JEPA): what changes for an application engineer (answer: mostly cost and latency today).
9. Evals: a golden set of 30 beats vibes.
10. Semantic dedup with embeddings: why fuzzy matching misses duplicates (generic example, no Vidysea data).
