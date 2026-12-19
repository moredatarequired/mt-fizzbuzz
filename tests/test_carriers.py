from random import Random

import pytest

from mt_smuggle import (
    Solver,
    selectors_for_bits,
    selectors_for_bytes,
    selectors_for_state,
)


def replay(prefix, suffix):
    assert all(0xE0100 <= ord(ch) <= 0xE01EF for ch in suffix)
    return Random(int.from_bytes((prefix + suffix).encode(), "big"))


@pytest.mark.parametrize(
    ("prefix", "size"), [("🎲", 1), ("fizzbuzz", 6), ("abcdefghijkl", 11), ("🎲", 880)]
)
def test_dense(prefix, size):
    data = Random(size).randbytes(size)
    suffix = selectors_for_bytes(prefix, data)
    assert replay(prefix, suffix).randbytes(size) == data


def test_sparse():
    for nonce in (0, 3, 5):
        draws = [(3, (i % 3 == 0) + 2 * (i % 5 == 0)) for i in range(1, 101)]
        r = replay("🎲", selectors_for_bits("🎲", draws, nonce=nonce))
        assert [r.choice(range(4)) for _ in draws] == [x for _, x in draws]


def test_chained_carriers():
    s = Solver()
    for i in range(227):
        s.choice("abcd", "abcd"[i % 4])
    r = replay("abcd", s.selectors("abcd"))
    assert all(r.choice("abcd") == "abcd"[i % 4] for i in range(227))
    s = Solver().random(0.75).getrandbits(7, 104).randbytes(b"abcde")
    r = replay("abcd", s.selectors("abcd"))
    assert r.random() == 0.75
    assert r.getrandbits(7) == 104
    assert r.randbytes(5) == b"abcde"


def test_limits():
    assert selectors_for_bytes("test", b"") == ""
    assert selectors_for_bits("test", []) == ""
    for prefix in ("", "bad", "\0" * 4):
        with pytest.raises(ValueError):
            selectors_for_bytes(prefix, b"abc")
    with pytest.raises(ValueError):
        selectors_for_bytes("test", bytes(881))
    with pytest.raises(ValueError):
        selectors_for_bits("test", [(3, 8)])


def test_full_state_selectors():
    r = Random(123)
    tails = [[value] * 623 for value in (0, 0xFFFFFFFF, 0xF0F0F0F0)]
    tails.extend([r.getrandbits(32) for _ in range(623)] for _ in range(16))
    for tail in tails:
        words = [0x80000000, *tail]
        state = (3, tuple(words + [624]), None)
        suffix = selectors_for_state(words)
        assert selectors_for_state(state) == selectors_for_state(state[1]) == suffix
        assert len(suffix) == 4984
        assert all(0xE0100 <= ord(ch) <= 0xE01EF for ch in suffix)
        data = ("🎲" + suffix).encode("u32")[8::4]
        assert max(data) < 0xF0 and any(data[:4])
        assert Random(int.from_bytes(data, "big")).getstate() == state
    with pytest.raises(ValueError):
        selectors_for_state(r.getstate())
