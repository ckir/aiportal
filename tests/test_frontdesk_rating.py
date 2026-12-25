from aiportal.frontdesk.rating import standings


def ratings(results, **settings):
    settings = {"min_votes": 1, "min_matchups": 1, "prior": 1.0} | settings
    return {s.editor_id: s.rating for s in standings(results, **settings)}


def test_one_three_way_matchup():
    assert ratings([{"a": 5, "b": 3, "c": 2}]) == {"a": 1568, "b": 1493, "c": 1438}


def test_a_clean_sweep_stays_bounded():
    assert ratings([{"a": 5, "b": 0}]) == {"a": 1642, "b": 1358}
    assert ratings([{"a": 500, "b": 0}]) == {"a": 1956, "b": 1044}


def test_appearing_more_often_with_the_same_share_changes_little():
    three, six = ratings([{"a": 3, "b": 2}] * 3), ratings([{"a": 3, "b": 2}] * 6)
    assert three == {"a": 1531, "b": 1469} and six == {"a": 1533, "b": 1467}


def test_a_cycle_is_level():
    assert ratings([{"a": 5, "b": 0}, {"b": 5, "c": 0}, {"c": 5, "a": 0}]) == {"a": 1500, "b": 1500, "c": 1500}


def test_the_order_of_results_does_not_matter():
    results = [{"a": 4, "b": 1}, {"a": 4, "c": 1}, {"a": 4, "d": 1}, {"b": 3, "c": 2}]
    assert ratings(results) == ratings(results[::-1]) == {"a": 1641, "b": 1473, "c": 1433, "d": 1453}


def test_a_matchup_below_the_minimum_counts_for_nothing():
    table = standings([{"a": 4, "b": 0}, {"a": 0, "b": 5}], min_votes=5, min_matchups=1, prior=1.0)
    assert [(s.editor_id, s.rating, s.matchups, s.won, s.pair_wins, s.pair_losses) for s in table] == [
        ("b", 1642, 1, 1, 5, 0), ("a", 1358, 1, 0, 0, 5)]


def test_a_model_with_too_few_matchups_has_no_rating_and_is_listed_after_the_rated():
    results = [{"a": 5, "b": 0}] * 3 + [{"c": 5, "a": 0}]
    table = standings(results, min_votes=5, min_matchups=3, prior=1.0)
    assert [s.editor_id for s in table] == ["a", "b", "c"] and table[2].rating is None and table[2].matchups == 1
    assert (table[0].rating, table[1].rating) == (1561, 1204)


def test_a_tie_for_first_is_nobody_s_win():
    table = standings([{"a": 3, "b": 3}], min_votes=1, min_matchups=1, prior=1.0)
    assert [(s.editor_id, s.won, s.rating) for s in table] == [("a", 0, 1500), ("b", 0, 1500)]


def test_no_results_give_an_empty_table():
    assert standings([], min_votes=1, min_matchups=1, prior=1.0) == []


def test_a_model_only_in_unqualified_matchups_is_listed_last_with_zeros():
    table = standings([{"a": 5, "b": 0}, {"a": 1, "c": 3}], min_votes=5, min_matchups=1, prior=1.0)
    last = table[-1]
    assert [s.editor_id for s in table] == ["a", "b", "c"]
    assert (last.rating, last.matchups, last.won, last.pair_wins, last.pair_losses) == (None, 0, 0, 0, 0)


def test_a_result_with_one_entry_counts_for_nothing():
    table = standings([{"a": 9}], min_votes=1, min_matchups=1, prior=1.0)
    assert [(s.editor_id, s.rating, s.matchups, s.won, s.pair_wins, s.pair_losses) for s in table] == [
        ("a", None, 0, 0, 0, 0)]
    table = standings([{"a": 5, "b": 0}, {"a": 9}], min_votes=1, min_matchups=1, prior=1.0)
    assert [(s.editor_id, s.rating, s.matchups) for s in table] == [("a", 1642, 1), ("b", 1358, 1)]


def test_an_empty_result_is_ignored():
    assert standings([{}], min_votes=1, min_matchups=1, prior=1.0) == []
