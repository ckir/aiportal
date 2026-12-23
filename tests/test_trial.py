import pytest
from conftest import MSG

from aiportal.trial import Budget, BudgetSpent, cut_material, plant


def words(n):
    return " ".join(f"w{i}" for i in range(n))


def test_budget_stops_before_the_extra_call(g, client):
    g.answer("m", "ok", routed_via="standin/m")
    budget = Budget(client, 2)
    for _ in range(2):
        assert budget.complete("m", MSG, purpose="t", max_tokens=8, timeout_s=5).is_usable
    with pytest.raises(BudgetSpent):
        budget.complete("m", MSG, purpose="t", max_tokens=8, timeout_s=5)
    assert len(g.requests) == 2
    assert budget.used == 2


def test_plant_goes_after_first_real_paragraph():
    assert plant("# Title\n\n" + words(50) + "\n\n" + words(50), "PLANTED.") == "# Title\n\n" + words(50) + "\n\nPLANTED.\n\n" + words(50)


def test_plant_is_appended_when_no_paragraph_is_long_enough():
    assert plant("Short.", "PLANTED.") == "Short.\n\nPLANTED."


def test_cut_material():
    assert cut_material("a\n\nb", 100) == "a\n\nb"
    assert cut_material("aaaa\n\nbbbb\n\ncccc", 12) == "aaaa\n\nbbbb"
    assert cut_material("aaaa bbbb cccc", 12) == "aaaa bbbb"
    assert cut_material("a" * 20, 12) == "a" * 12
