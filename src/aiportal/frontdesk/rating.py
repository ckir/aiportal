"""The rating fit and the standings, from counted votes the caller passes in."""

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

Result = Mapping[str, int]  # one closed matchup: editor_id -> counted votes, every entry present


@dataclass(frozen=True)
class Standing:
    editor_id: str
    rating: int | None  # None: fewer than min_matchups qualifying matchups
    matchups: int  # qualifying matchups this model was in
    won: int  # of those, with strictly the most counted votes
    pair_wins: int  # counted votes for it, once per other entry in the matchup
    pair_losses: int  # counted votes for each other entry in its matchups


def fit(wins: Mapping[tuple[str, str], int], prior: float) -> dict[str, float]:
    ids = sorted({editor for pair in wins for editor in pair})
    theta = dict.fromkeys(ids, 0.0)
    groups = _connected_groups(wins)
    for _ in range(200):
        largest = 0.0
        for a in ids:
            gradient, curvature = -prior * theta[a], -prior
            for b in ids:
                games = wins.get((a, b), 0) + wins.get((b, a), 0)
                if a == b or games == 0:
                    continue
                expected = 1 / (1 + math.exp(theta[b] - theta[a]))
                gradient += wins.get((a, b), 0) - games * expected
                curvature -= games * expected * (1 - expected)
            step = max(-1.0, min(1.0, -gradient / curvature))
            theta[a] += step
            largest = max(largest, abs(step))
        # One model at a time, a shift shared by a whole group fades only as fast as the prior
        # pulls; at the maximum each group's mean is zero, so it is removed outright.
        for group in groups:
            mean = sum(theta[a] for a in group) / len(group)
            for a in group:
                theta[a] -= mean
            largest = max(largest, abs(mean))
        if largest < 1e-10:
            break
    return theta


def _connected_groups(pairs: Iterable[tuple[str, str]]) -> list[list[str]]:
    group_of: dict[str, set[str]] = {}
    for a, b in pairs:
        joined = group_of.get(a, {a}) | group_of.get(b, {b})
        for editor in joined:
            group_of[editor] = joined
    return sorted(sorted(group) for group in {id(group): group for group in group_of.values()}.values())


def standings(results: Sequence[Result], *, min_votes: int, min_matchups: int, prior: float) -> list[Standing]:
    # One entry alone makes no pair, so the fit would have no figure for its model.
    qualifying = [result for result in results if len(result) >= 2 and sum(result.values()) >= min_votes]
    wins = _pairwise_wins(qualifying)
    theta = fit(wins, prior)
    editors = {editor for result in results for editor in result}
    table = [_standing(editor, qualifying, theta, min_matchups) for editor in editors]
    return sorted(table, key=_rank)


def _pairwise_wins(results: Sequence[Result]) -> dict[tuple[str, str], int]:
    wins: dict[tuple[str, str], int] = {}
    for result in results:
        for a, votes in result.items():
            for b in result:
                if a != b:
                    wins[a, b] = wins.get((a, b), 0) + votes
    return wins


def _standing(editor: str, qualifying: Sequence[Result], theta: Mapping[str, float], min_matchups: int) -> Standing:
    own = [result for result in qualifying if editor in result]
    rating = None
    if own and len(own) >= min_matchups:
        rating = round(1500 + 400 * theta[editor] / math.log(10))
    return Standing(
        editor_id=editor,
        rating=rating,
        matchups=len(own),
        won=sum(all(result[editor] > votes for other, votes in result.items() if other != editor) for result in own),
        pair_wins=sum(result[editor] * (len(result) - 1) for result in own),
        pair_losses=sum(sum(result.values()) - result[editor] for result in own),
    )


def _rank(standing: Standing) -> tuple[bool, int, str]:
    # Rated models first, by rating; the unrated after them, by how many matchups they have.
    if standing.rating is None:
        return True, -standing.matchups, standing.editor_id
    return False, -standing.rating, standing.editor_id
