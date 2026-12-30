"""Gate T in small: a difficult visitor at the page, and that it notices a wrong answer."""

import pytest

from house_fetch import tester


@pytest.mark.timeout(240)
@pytest.mark.parametrize("seed", [25000, 28002])                            # 28002: takes a block off the full table by hand
def test_a_difficult_visitor(seed):
    r = tester.visit(seed)
    assert r.ok and r.numbers["fetched"] >= 4, r


def test_a_wrong_answer_is_noticed(monkeypatch):
    demo, _ = tester.page(None)
    real = demo.executor._empty_handed

    def forgets(*what):
        demo.executor.came_from.clear()
        return (yield from real(*what))
    monkeypatch.setattr(demo.executor, "_empty_handed", forgets)
    r = tester.visit(25002)
    assert not r.ok and r.label == "plan" and "You already fetched" in r.why, r
