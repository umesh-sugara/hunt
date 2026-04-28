from __future__ import annotations

from threading import Lock

from fastembed import TextEmbedding

from hunt.config import get_settings


_model: TextEmbedding | None = None
_lock = Lock()


def _get_model() -> TextEmbedding:
    global _model
    with _lock:
        if _model is None:
            settings = get_settings()
            _model = TextEmbedding(
                model_name=settings.embedding_model,
                cache_dir=settings.embedding_cache_dir,
            )
        return _model


def embed_one(text: str) -> list[float]:
    return embed_many([text])[0]


def embed_many(texts: list[str]) -> list[list[float]]:
    model = _get_model()
    return [v.tolist() for v in model.embed(texts)]
