import os

os.environ.setdefault("MONGODB_URI", "mongodb://localhost:27017")
os.environ.setdefault("MONGODB_DB_NAME", "hunt_test")
os.environ.setdefault("AUTH_SECRET", "test-secret-please-change-32bytes")

from hunt.reflect.thresholds import ThresholdSuggestion, suggest_thresholds


def test_suggest_with_no_jobs_returns_defaults():
    s = suggest_thresholds(jobs=[])
    assert isinstance(s, ThresholdSuggestion)
    assert s.match_threshold == 0.70
    assert s.legitimacy_threshold == 0.85


def test_suggest_raises_match_threshold_when_low_match_jobs_dont_convert():
    # Jobs with match < 0.7 all rejected; jobs >= 0.7 converted
    jobs = []
    for i in range(20):
        if i < 10:
            jobs.append({"match_score": 0.5, "status": "rejected"})
        else:
            jobs.append({"match_score": 0.85, "status": "interview"})
    s = suggest_thresholds(jobs=jobs)
    assert s.match_threshold > 0.70
    assert s.notes  # has explanatory notes


def test_suggest_lowers_legitimacy_when_no_correlation():
    # No correlation between legitimacy and outcome → can lower threshold
    jobs = []
    for i in range(20):
        jobs.append({"legitimacy_score": 0.7, "status": "interview" if i % 2 == 0 else "rejected"})
    s = suggest_thresholds(jobs=jobs)
    # With both outcomes evenly split below 0.85, threshold may be relaxed
    assert s.legitimacy_threshold <= 0.85
