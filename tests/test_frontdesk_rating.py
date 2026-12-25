import math
import random

from aiportal.frontdesk import rating
from aiportal.frontdesk.rating import fit, standings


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


def simulated_wins(ids, *, seed, matchups):
    rng = random.Random(seed)
    strength = {editor: rng.gauss(0, 1) for editor in ids}
    wins = {}
    for _ in range(matchups):
        entries = rng.sample(ids, 3)
        for a in rng.choices(entries, weights=[math.exp(strength[e]) for e in entries], k=20):
            for b in entries:
                if a != b:
                    wins[a, b] = wins.get((a, b), 0) + 1
    return wins


def assert_at_optimum(wins, theta, *, prior=1.0, limit=1e-8):
    for a in theta:
        gradient = -prior * theta[a]
        for b in theta:
            games = wins.get((a, b), 0) + wins.get((b, a), 0)
            gradient += wins.get((a, b), 0) - games / (1 + math.exp(theta[b] - theta[a]))
        assert abs(gradient) < limit, (a, gradient)


def test_the_fit_reaches_the_optimum_with_many_votes():
    wins = simulated_wins("abcdef", seed=1, matchups=300)
    assert_at_optimum(wins, fit(wins, 1.0))


def test_two_groups_that_never_meet_each_reach_the_optimum():
    wins = simulated_wins("abcdef", seed=3, matchups=300) | simulated_wins("ABCDEF", seed=4, matchups=200)
    assert_at_optimum(wins, fit(wins, 1.0))


def test_pair_counts_in_a_three_way_matchup():
    table = standings([{"a": 5, "b": 3, "c": 2}], min_votes=1, min_matchups=1, prior=1.0)
    assert {s.editor_id: (s.pair_wins, s.pair_losses) for s in table} == {"a": (10, 5), "b": (6, 7), "c": (4, 8)}


def test_a_three_way_tie_for_first_is_nobody_s_win():
    table = standings([{"a": 3, "b": 3, "c": 1}], min_votes=1, min_matchups=1, prior=1.0)
    assert {s.editor_id: s.won for s in table} == {"a": 0, "b": 0, "c": 0}


def test_unrated_models_are_ordered_by_matchups():
    table = standings([{"a": 5, "b": 0}, {"b": 5, "c": 0}], min_votes=1, min_matchups=3, prior=1.0)
    assert [(s.editor_id, s.rating, s.matchups) for s in table] == [("b", None, 2), ("a", None, 1), ("c", None, 1)]


def test_two_groups_joined_by_one_matchup_reach_the_optimum():
    wins = simulated_wins("abcdef", seed=1, matchups=300) | simulated_wins("ABCDEF", seed=2, matchups=300)
    for a, votes, others in (("a", 2, "bA"), ("b", 2, "aA"), ("A", 1, "ab")):
        for b in others:
            wins[a, b] = wins.get((a, b), 0) + votes
    assert_at_optimum(wins, fit(wins, 1.0))


def test_a_total_sweep_among_many_models_is_finite():
    result = dict.fromkeys("bcdefghijkl", 0) | {"a": 2000}
    assert ratings([result]) == {"a": 2775} | dict.fromkeys("bcdefghijkl", 1384)


def test_the_fit_stops_well_before_its_round_limit(monkeypatch):
    # Seed 12 ran all 100 rounds while the line search judged a step by the objective alone.
    wins = simulated_wins("abcdefghijkl", seed=12, matchups=3000)
    original, calls = rating._derivatives, []

    def counted(*arguments):
        calls.append(None)
        return original(*arguments)

    monkeypatch.setattr(rating, "_derivatives", counted)
    fit(wins, 1.0)
    assert len(calls) < 40


def chain(models, big, z_wins, z_losses):
    """Each model beat the next `big` times; "z" beat the first and lost to the last."""
    ids = [f"m{i:02d}" for i in range(models)]
    wins = {(ids[i], ids[i + 1]): big for i in range(models - 1)}
    wins["z", ids[0]] = z_wins
    wins[ids[-1], "z"] = z_losses
    return wins


def test_a_long_chain_reaches_the_optimum():
    wins = chain(40, 1000, 50, 5)
    assert_at_optimum(wins, fit(wins, 1.0))
    wins = chain(30, 30, 3, 1)
    assert_at_optimum(wins, fit(wins, 0.1), prior=0.1)


def test_the_fit_never_raises_on_a_small_prior():
    wins = chain(20, 10**4, 20, 2)
    theta = fit(wins, 0.01)
    assert all(map(math.isfinite, theta.values()))
    assert_at_optimum(wins, theta, prior=0.01)


def test_the_smallest_accepted_prior_gives_finite_values():
    theta = fit({("a", "b"): 5}, 1e-6)
    assert set(theta) == {"a", "b"} and all(map(math.isfinite, theta.values()))


def test_a_million_votes_stay_finite():
    wins = {("a", f"s{i:02d}"): 10**6 for i in range(59)}
    theta = fit(wins, 1.0)
    assert all(map(math.isfinite, theta.values()))
    assert_at_optimum(wins, theta, limit=1e-6)
