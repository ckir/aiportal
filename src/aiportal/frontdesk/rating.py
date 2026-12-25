"""The rating fit and the standings, from counted votes the caller passes in."""

import math
from collections.abc import Mapping, Sequence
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
    """The theta that maximises the log likelihood of `wins` less `prior / 2 * sum(theta ** 2)`,
    by Newton's method on all models at once."""
    ids = sorted({editor for pair in wins for editor in pair})
    theta = dict.fromkeys(ids, 0.0)
    for _ in range(100):
        gradient, matrix = _derivatives(ids, wins, prior, theta)
        if all(abs(slope) < 1e-9 for slope in gradient):
            break
        theta = _line_search(ids, wins, prior, theta, _solve(matrix, gradient))
    return theta


def _derivatives(
    ids: Sequence[str], wins: Mapping[tuple[str, str], int], prior: float, theta: Mapping[str, float]
) -> tuple[list[float], list[list[float]]]:
    """The objective's gradient and the negative of its matrix of second derivatives, in `ids` order."""
    matrix = [[0.0] * len(ids) for _ in ids]
    for i, a in enumerate(ids):
        matrix[i][i] = prior
        for j, b in enumerate(ids):
            games = wins.get((a, b), 0) + wins.get((b, a), 0)
            if a == b or games == 0:
                continue
            expected = _sigmoid(theta[a] - theta[b])
            curvature = games * expected * (1 - expected)
            matrix[i][i] += curvature
            matrix[i][j] = -curvature
    return _gradient(ids, wins, prior, theta), matrix


def _gradient(
    ids: Sequence[str], wins: Mapping[tuple[str, str], int], prior: float, theta: Mapping[str, float]
) -> list[float]:
    gradient = [-prior * theta[a] for a in ids]
    for i, a in enumerate(ids):
        for b in ids:
            won, lost = wins.get((a, b), 0), wins.get((b, a), 0)
            if a == b or won + lost == 0:
                continue
            expected = _sigmoid(theta[a] - theta[b])
            # Not `won - (won + lost) * expected`: that subtracts two large, nearly equal numbers.
            gradient[i] += won * (1 - expected) - lost * expected
    return gradient


def _sigmoid(difference: float) -> float:
    # Each branch keeps the argument of `exp` at or below zero, so it cannot overflow.
    if difference >= 0:
        return 1 / (1 + math.exp(-difference))
    odds = math.exp(difference)
    return odds / (1 + odds)


def _solve(matrix: Sequence[Sequence[float]], vector: Sequence[float]) -> list[float]:
    # Gaussian elimination without pivoting: the matrix is symmetric positive definite.
    rows = [[*row, value] for row, value in zip(matrix, vector)]
    size = len(rows)
    for i in range(size):
        for below in range(i + 1, size):
            factor = rows[below][i] / rows[i][i]
            for column in range(i, size + 1):
                rows[below][column] -= factor * rows[i][column]
    solution = [0.0] * size
    for i in reversed(range(size)):
        known = sum(rows[i][column] * solution[column] for column in range(i + 1, size))
        solution[i] = (rows[i][size] - known) / rows[i][i]
    return solution


def _line_search(
    ids: Sequence[str],
    wins: Mapping[tuple[str, str], int],
    prior: float,
    theta: Mapping[str, float],
    direction: Sequence[float],
) -> dict[str, float]:
    """`theta` moved along `direction`, the step halved until the objective is not lower or still
    rises along `direction` at the new point."""
    before = _objective(wins, prior, theta)
    scale = 1.0
    while True:
        trial = {editor: theta[editor] + scale * step for editor, step in zip(ids, direction)}
        if scale < 1e-12 or _objective(wins, prior, trial) >= before:
            return trial
        # Near the maximum a good step gains less than the objective's rounding error. The
        # objective is concave, so a slope still upward here means the step did not lower it.
        if sum(slope * step for slope, step in zip(_gradient(ids, wins, prior, trial), direction)) >= 0:
            return trial
        scale /= 2


def _objective(wins: Mapping[tuple[str, str], int], prior: float, theta: Mapping[str, float]) -> float:
    total = -prior / 2 * sum(value**2 for value in theta.values())
    for (a, b), count in wins.items():
        total += count * _log_sigmoid(theta[a] - theta[b])
    return total


def _log_sigmoid(difference: float) -> float:
    # Far below zero the logarithm equals its argument, and `exp` would overflow.
    return difference if difference < -30 else -math.log1p(math.exp(-difference))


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
