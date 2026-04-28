import os

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.embed.fastembed import embed_one, embed_many


def test_embed_one_returns_unit_vector():
    v = embed_one("hello world")
    assert len(v) == 384  # BGE-small dim
    norm_sq = sum(x * x for x in v)
    assert 0.99 < norm_sq < 1.01


def test_embed_many_returns_one_per_input():
    vs = embed_many(["a", "b", "c"])
    assert len(vs) == 3
    assert all(len(v) == 384 for v in vs)


def test_embed_one_is_deterministic():
    a = embed_one("same text")
    b = embed_one("same text")
    assert a == b
