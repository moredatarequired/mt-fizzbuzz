"""CPython's 32-bit MT19937 state and integer seed conversions."""

from operator import index

N = 624
M = 397
MASK = 0xFFFFFFFF
HIGH = 0x80000000
LOW = 0x7FFFFFFF
MATRIX = 0x9908B0DF


def mix(x):
    return ((x ^ (x >> 30)) * 1664525) & MASK


def mix2(x):
    return ((x ^ (x >> 30)) * 1566083941) & MASK


def _initial():
    state = [19650218]
    for i in range(1, N):
        x = state[-1]
        state.append((1812433253 * (x ^ (x >> 30)) + i) & MASK)
    return tuple(state)


INITIAL = _initial()


def untemper(y):
    """Undo the output transform on one 32-bit word."""
    y ^= y >> 18
    y ^= (y << 15) & 0xEFC60000
    for mask in (0x1680, 0xC4000, 0xD200000, 0x90000000):
        y ^= (y << 7) & mask
    y ^= y >> 11
    return y ^ (y >> 22)


def twist_pair(a, b):
    return (((a & HIGH) | (b & LOW)) >> 1) ^ (MATRIX if b & 1 else 0)


def temper(x):
    x ^= x >> 11
    x ^= (x << 7) & 0x9D2C5680
    x ^= (x << 15) & 0xEFC60000
    return x ^ (x >> 18)


def undo_final(state, end):
    """Undo the second init_by_array loop, whose last updated slot is end."""
    p = list(state)
    for i in range(end, 0, -1):
        left = p[i - 1] if i > 1 else p[-1]
        p[i] = ((p[i] + i) & MASK) ^ mix2(left)
    for i in range(N - 1, end, -1):
        p[i] = ((p[i] + i) & MASK) ^ mix2(p[i - 1])
    return p


def state_words(state):
    """Validate a fresh CPython state and return its 624 words."""
    if len(state) == 3 and state[0] == 3:
        state = state[1]
    if len(state) == N + 1 and state[-1] == N:
        state = state[:-1]
    if len(state) != N or state[0] != HIGH:
        raise ValueError("expected a freshly seeded MT19937 state")
    words = [index(x) for x in state]
    if not all(0 <= x <= MASK for x in words):
        raise ValueError("state words must be unsigned 32-bit integers")
    return words


def state_to_seed(state):
    """Return one integer reproducing the given freshly seeded CPython state.

    Accept 624 words, the 625-item internal tuple, or Random.getstate().
    Word zero must be 0x80000000 and the index (if given) must be 624.
    The Gaussian cache isn't part of MT and is ignored.
    """
    words = state_words(state)
    # Exactly 624 keys: update 1..623 then 1 again. The intermediate
    # value of slot 1 is free. Choose it to keep the highest key nonzero.
    p = undo_final(words, 1)
    first = p[1]
    p[1] = ((first - 624) & MASK) ^ mix(p[-1])
    keys = bytearray()
    left = INITIAL[0]
    for i in range(1, N):
        key = (p[i] - (INITIAL[i] ^ mix(left)) - (i - 1)) & MASK
        keys.extend(key.to_bytes(4, "little"))
        left = p[i]
    keys.extend((1).to_bytes(4, "little"))
    return int.from_bytes(keys, "little")
