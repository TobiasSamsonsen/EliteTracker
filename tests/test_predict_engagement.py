from elitetracker.predict.sync import engagement_summary


def test_engagement_counts_new_and_returning_per_division():
    engaged = {
        "2026_eliteserien_28": ["a", "b"],
        "2026_eliteserien_29": ["b", "c", "d"],
        "2026_eliteserien_30": ["a", "c"],
        "2026_obosligaen_30": ["a"],
    }
    out = engagement_summary(engaged)
    assert out["2026_eliteserien_28"] == {"players": 2, "new": 2, "returning": 0}
    assert out["2026_eliteserien_29"] == {"players": 3, "new": 2, "returning": 1}
    assert out["2026_eliteserien_30"] == {"players": 2, "new": 0, "returning": 1}
    # Each division keeps its own history.
    assert out["2026_obosligaen_30"] == {"players": 1, "new": 1, "returning": 0}


def test_rounds_sort_numerically_not_as_text():
    out = engagement_summary({"2026_eliteserien_10": ["a"], "2026_eliteserien_9": ["a"]})
    assert out["2026_eliteserien_9"]["new"] == 1
    assert out["2026_eliteserien_10"] == {"players": 1, "new": 0, "returning": 1}
