from random import Random

import pytest

from mt_smuggle import Solver, state_to_seed
from mt_smuggle.core import HIGH, temper, untemper


def test_invert_state():
    rng = Random(2026)
    for _ in range(16):
        words = [HIGH] + [rng.getrandbits(32) for _ in range(623)]
        expected = (3, tuple(words + [624]), None)
        seed = state_to_seed(words)
        assert Random(seed).getstate() == expected
        assert state_to_seed(expected) == state_to_seed(expected[1]) == seed


def test_invalid_states():
    rng = Random(2)
    rng.random()
    for state in (rng.getstate(), [0] * 624, [HIGH] * 623, [HIGH] * 623 + [1 << 32]):
        with pytest.raises(ValueError):
            state_to_seed(state)


def test_temper():
    for i in range(32):
        assert untemper(temper(1 << i)) == 1 << i


@pytest.mark.parametrize("count", [0, 1, 226, 227, 228, 396, 397, 623, 624, 625, 1249])
def test_prefix_and_wrap(count):
    data = Random(123).randbytes(4 * count)
    seed = Solver().randbytes(data).seed()
    assert Random(seed).randbytes(len(data)) == data


@pytest.mark.parametrize("padding", [0, 420])
def test_mixed_draws(padding):
    s = Solver()
    for i in range(padding):
        s.getrandbits(3, i % 8)
    s.getrandbits(0, 0).getrandbits(71, 2**70 + 33)
    s.randrange(10, value=7).randrange(13, -20, -3, value=-14)
    s.randrange(2**100, value=2**99)
    s.choice(["green", "blue"], "blue").random(0.625).randbytes(b"abcde")
    # Deliberately force two rejected draws before index 2.
    s.getrandbits(3, 7).getrandbits(3, 5).choice(range(4), 2)
    r = Random(s.seed())
    assert [r.getrandbits(3) for _ in range(padding)] == [i % 8 for i in range(padding)]
    assert r.getrandbits(0) == 0
    assert r.getrandbits(71) == 2**70 + 33
    assert r.randrange(10) == 7
    assert r.randrange(13, -20, -3) == -14
    assert r.randrange(2**100) == 2**99
    assert r.choice(["green", "blue"]) == "blue"
    assert r.random() == 0.625
    assert r.randbytes(5) == b"abcde"
    assert r.choice(range(4)) == 2


def test_impossible():
    with pytest.raises(ValueError, match="inconsistent"):
        Solver().randbytes(bytes(2496)).seed()
    with pytest.raises(ValueError):
        Solver().random(2**-54)
    with pytest.raises(ValueError):
        Solver().getrandbits(3, 8)
    with pytest.raises(ValueError):
        Solver().randrange(1, 9, 2, value=2)


def test_rejection_aware_calls():
    deck = list("abaca")
    target = list("aacba")
    plan = Solver().choice("abcd", "c").randint(-2, 3, 3).shuffle(deck, target)
    assert deck == list("abaca")
    # Force a rejection in choice, randint and the first Fisher-Yates swap.
    seed = plan.seed(reject_at=[0, 2, 4])
    raw = Random(seed)
    for size, accepted in [(4, 2), (6, 5), (5, 0)]:
        assert raw.getrandbits(3) >= size
        assert raw.getrandbits(3) == accepted
    r = Random(seed)
    assert r.choice("abcd") == "c"
    assert r.randint(-2, 3) == 3
    r.shuffle(deck)
    assert deck == target


def test_invalid_plans():
    plan = Solver()
    for target in ("ab", "aac"):
        with pytest.raises(ValueError):
            plan.shuffle("abc", target)
    with pytest.raises(ValueError):
        plan.randint(1, 6, 7)
    with pytest.raises(ValueError):
        plan.getrandbits(3, 2).seed(reject_at=[0])
    with pytest.raises(ValueError):
        plan.seed(reject_at=[1])
    assert Random(plan.seed()).getrandbits(3) == 2
