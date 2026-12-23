"""The held-out sentences: right counts, repeatable from the key, new, and inside the agreed grammar."""

from collections import Counter

from house_fetch.planning import sentences as x
from house_fetch.planning.spec import reference


def test_counts_repeatability_and_no_overlap():
    f, r = x.fetches("abc123"), x.refusals("abc123")
    assert len(f) == 1200 and set(Counter((s.object, s.room) for s in f).values()) == {100}
    assert len(r) == 144 and set(Counter(s.kind for s in r).values()) == {24}
    assert x.digest(f) == x.digest(x.fetches("abc123")) != x.digest(x.fetches("abc124"))
    texts = [x.plain(s.instruction) for s in f + r]
    assert len(set(texts)) == len(texts) and not set(texts) & x.shared()
    assert all(len(s.instruction) <= 200 for s in f + r)
    dev = [f[0].instruction.upper(), r[0].instruction]
    assert not {x.plain(d) for d in dev} & {x.plain(s.instruction) for s in x.fetches("abc123", exclude=dev)}


def test_the_expected_answers_follow_the_spec():
    """The reference planner is the spec's executable meaning: it must agree with how each sentence was built."""
    for key in ("k1", "k2", "k3"):
        for s in x.fetches(key) + x.refusals(key):
            try:
                assert reference.read(s.instruction) == (s.object, s.room), s
            except reference.Refused as e:
                assert e.code == s.code, s
