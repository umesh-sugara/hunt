"""Lead sources. Each exposes `fetch(http_get) -> list[Lead]`; `http_get` is injected so tests run
on recorded payloads. Only feeds whose terms allow reading are here (plan-questions Q1)."""


class SourceSkipped(RuntimeError):
    """The source cannot run in this environment (not an error in the feed)."""
