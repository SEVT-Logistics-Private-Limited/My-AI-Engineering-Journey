"""The joint test with the planner side, rehearsed against the reference planner behind real HTTP."""

import json

import pytest

from house_fetch import joint
from house_fetch.planning import sentences

KEY = "0" * 40


@pytest.fixture(scope="module")
def planner():
    url, server = joint.stand_in()
    yield url
    server.terminate()


def test_a_healthy_planner_is_found(planner):
    assert joint.awake(planner, 5)["planner_version"] == "reference"
    assert joint.awake("http://127.0.0.1:9", 0) is None


def test_the_shared_cases_agree_over_http(planner):
    cases = joint.conditions(planner, KEY, 40000, per_pair=1, per_kind=1)[0]
    assert len(cases.seeds) == 100
    bad = [r for r in map(cases.test, cases.seeds) if not r.ok]
    assert not bad, bad


@pytest.mark.parametrize("stage", [1, 3])
def test_a_new_sentence_ends_on_the_drop_table(planner, stage):
    fetches = joint.conditions(planner, KEY, 40000 + stage, stage, per_pair=1, per_kind=1)[1]
    assert len(fetches.seeds) == 12
    r = fetches.test(fetches.seeds[4 * stage - 1])
    assert r.ok, r


def test_refusals_carry_the_right_code_and_move_nothing(planner):
    refusals = joint.conditions(planner, KEY, 40000, per_pair=1, per_kind=2)[2]
    bad = [r for r in map(refusals.test, refusals.seeds) if not r.ok]
    assert len(refusals.seeds) == 12 and not bad, bad


def test_the_rule_planner_answering_instead_is_a_failure():
    _, fetches, refusals = joint.conditions("http://127.0.0.1:9", KEY, 40000, per_pair=1, per_kind=1)
    for c in (fetches, refusals):
        r = c.test(c.seeds[0])
        assert not r.ok and r.label == "plan" and "fallback" in r.why


def test_a_wrong_answer_names_the_sentence(planner, monkeypatch):
    fetches = joint.conditions(planner, KEY, 40000, per_pair=1, per_kind=1)[1]
    asked = fetches.test.keywords["asked"]
    asked[0] = sentences.Sentence("bring the blue block from bedroom 1", "fetch", "RED_BLOCK", "KITCHEN")
    r = fetches.test(40000)
    assert not r.ok and "bring the blue block from bedroom 1" in r.why and "BLUE_BLOCK from BEDROOM_1" in r.why


def test_used_sentences_are_left_out(tmp_path):
    first = sentences.fetches(KEY, 2)
    f = tmp_path / "dev.jsonl"
    f.write_text(json.dumps({"instruction": first[0].instruction}) + "\n" + first[1].instruction.upper() + "\n\n")
    left = joint.read_sentences(f)
    again = {sentences.plain(s.instruction) for s in sentences.fetches(KEY, 2, left)}
    assert len(left) == 2 and not again & {sentences.plain(s.instruction) for s in first[:2]}
