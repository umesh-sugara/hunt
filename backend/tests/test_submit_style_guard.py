import os

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.submit.safety.style_guard import banned_phrases, is_clean


def test_empty_text_is_clean():
    ok, hits = is_clean("")
    assert ok is True
    assert hits == []


def test_clean_text_passes():
    ok, hits = is_clean(
        "I built a multi-agent RAG pipeline at Vidysea that processes 59K career "
        "documents with semantic dedup across 46 portals."
    )
    assert ok is True
    assert hits == []


def test_as_an_ai_caught():
    ok, hits = is_clean("As an AI, I would approach this by...")
    assert ok is False
    assert any("as an? AI" in h for h in hits)


def test_im_passionate_caught():
    ok, hits = is_clean("I'm passionate about machine learning.")
    assert ok is False
    assert any("passionate" in h for h in hits)


def test_synergize_caught():
    ok, _ = is_clean("Let's synergize our efforts.")
    assert ok is False


def test_leverage_caught():
    ok, _ = is_clean("We leverage Python and FastAPI.")
    assert ok is False


def test_cutting_edge_caught():
    ok, _ = is_clean("Working with cutting-edge AI technology.")
    assert ok is False


def test_case_insensitive():
    ok, _ = is_clean("AS AN AI ASSISTANT, I helped users.")
    assert ok is False


def test_multiple_hits_all_listed():
    ok, hits = is_clean("As an AI, I leverage cutting-edge tools to synergize teams.")
    assert ok is False
    assert len(hits) >= 4


def test_banned_phrases_exposed():
    phrases = banned_phrases()
    assert isinstance(phrases, tuple)
    assert len(phrases) > 10
