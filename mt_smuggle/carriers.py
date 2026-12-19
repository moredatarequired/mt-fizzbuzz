"""Construct UTF-8 and UTF-32 variation-selector suffixes for integer seeds."""

from random import Random
from struct import iter_unpack, pack

from .columns import BASE, OFFSETS, STRIDE, advance, columns
from .core import (
    HIGH,
    INITIAL,
    MASK,
    mix,
    mix2,
    state_words,
    temper,
    twist_pair,
    undo_final,
    untemper,
)

LIMBS = tuple(BASE + k for k in OFFSETS)
INV = pow(1664525, -1, 1 << 32)


def _prefix(text):
    raw = text.encode()
    if not raw or len(raw) % 4 or raw.startswith(b"\0" * 4):
        raise ValueError("expected whole 4-byte UTF-8 limbs with a nonzero first limb")
    return [x for (x,) in iter_unpack(">I", raw)][::-1]


def _suffix(keys, fixed):
    assert keys[-len(fixed) :] == fixed
    data = b"".join(pack(">I", x) for x in reversed(keys[: -len(fixed)]))
    return data.decode()


def _back(value, above, j, limb):
    x = ((((value - limb - j) & MASK) ^ above) * INV) & MASK
    return x ^ (x >> 30)


def _bridge(left, goal, above, j, fixed, rng):
    """Join two values along a row. Reserve five free limbs for a 2+3 join."""
    for h, k in enumerate(reversed(fixed), 1):
        goal = _back(goal, above[-h], j + len(above) - h, k)
    extra = len(above) - len(fixed) - 5
    keys = rng.choices(LIMBS, k=extra)
    for x, k in zip(above, keys):
        left = ((x ^ mix(left)) + j + k) & MASK
        j += 1
    a, b, c, d, e = above[extra : extra + 5]
    table = {}
    first = (a ^ mix(left)) + j
    for k1 in LIMBS:
        second = (b ^ mix((first + k1) & MASK)) + j + 1
        for k2 in LIMBS:
            table[(second + k2) & MASK] = (k1, k2)
    for k5 in LIMBS:
        v4 = _back(goal, e, j + 4, k5)
        for k4 in LIMBS:
            v3 = _back(v4, d, j + 3, k4)
            for k3 in LIMBS:
                hit = table.get(_back(v3, c, j + 2, k3))
                if hit:
                    return keys + list(hit) + [k3, k4, k5] + fixed
    raise RuntimeError("bridge search exhausted; retry with a different nonce")


def _fill(row, keys, r, start, end, left, limbs):
    for i, k in zip(range(start, end + 1), limbs):
        j = r * STRIDE + i - 1
        keys[j] = k
        left = row[i] = ((row[i] ^ mix(left)) + j + k) & MASK


def _finish(row, end, bridge):
    # The final loop starts at end+1, wrapping via the *updated* slot 623.
    state = [HIGH] + [0] * STRIDE
    left = bridge
    for i in list(range(end + 1, 624)) + list(range(1, end + 1)):
        left = state[i] = ((row[i] ^ mix2(left)) - i) & MASK
    return state


def selectors_for_bytes(prefix, data, *, nonce=0):
    """Return a suffix producing data via randbytes(len(data)).

    Up to 880 bytes for 4- or 8-byte prefixes. Each additional 4 prefix
    bytes reduces capacity by 4 bytes. Nonce selects a deterministic search.
    """
    fixed = _prefix(prefix)
    n = (len(data) + 3) // 4
    stop = 396 + n
    width = max(7, 5 + len(fixed))
    end = stop + width
    if end > 623:
        raise ValueError("payload and prefix exceed available columns")
    if not n:
        return ""
    rng = Random(nonce)
    keys = [0] * (6 * STRIDE + end)
    bridges = [rng.getrandbits(32) for _ in range(7)]
    # At the wrap, slot 1 uses the previous row's 623. In row zero only,
    # it uses the original initializer. Save separate copies of each row.
    rows = [INITIAL]
    left = INITIAL[0]
    for r, goal in enumerate(bridges):
        row = list(rows[-1])
        _fill(row, keys, r, 1, 395, left, rng.choices(LIMBS, k=395))
        if r < 6:
            _fill(row, keys, r, end + 1, 623, goal, rng.choices(LIMBS, k=623 - end))
            left = row[623] if end < 623 else goal
        rows.append(row)
    # Slot 396 may change in the two-column search. Its *final* value
    # is needed to invert the second loop, so first choose a provisional
    # path and hold its endpoint fixed.
    lefts = [row[395] for row in rows[1:]]
    for _ in range(32):
        witness = advance(lefts, INITIAL[396], rng.choices(OFFSETS, k=7), 396)
        rows[-1][396] = witness[-1]
        state = _finish(rows[-1], end, bridges[-1])
        targets = []
        for h in range(n):
            part = data[4 * h : 4 * h + 4]
            word = int.from_bytes(part, "little") << (32 - 8 * len(part))
            i = h + 397
            state[i] = untemper(word) ^ twist_pair(state[h], state[h + 1])
            targets.append(((state[i] + i) & MASK) ^ mix2(state[i - 1]))

        solution = columns(lefts, targets, rng, witness)
        if solution is not None:
            break
    else:
        raise RuntimeError("column search exhausted; retry with a different nonce")

    for i, col in enumerate(solution, 396):
        for r, value in enumerate(col):
            j = r * STRIDE + i - 1
            keys[j] = (value - (rows[r][i] ^ mix(rows[r + 1][i - 1])) - j) & MASK
            rows[r + 1][i] = value
    for r, goal in enumerate(bridges):
        row = rows[r + 1]
        row[stop + 1 : end + 1] = rows[r][stop + 1 : end + 1]
        limbs = _bridge(
            row[stop],
            goal,
            row[stop + 1 : end + 1],
            r * STRIDE + stop,
            fixed if r == 6 else [],
            rng,
        )
        _fill(row, keys, r, stop + 1, end, row[stop], limbs)
        assert row[end] == goal
    return _suffix(keys, fixed)


def selectors_for_bits(prefix, draws, *, nonce=0):
    """Produce a compact suffix for a sequence of (width, value) draws.

    Each draw consumes one word. Use (len(seq).bit_length(), index)
    for choice. Widths 1..3 are supported, with no rejection draws.
    """
    fixed = _prefix(prefix)
    draws = list(draws)
    if any(not (1 <= w <= 3 and 0 <= x < 1 << w) for w, x in draws):
        raise ValueError("expected (width, value) pairs with widths 1..3")
    n = len(draws)
    end = n + 5 + len(fixed)
    if n > 227 or end >= 397:
        raise ValueError("sparse payload or prefix too long")
    if not n:
        return ""
    rng = Random(nonce)
    for _ in range(64):
        suffix = _sparse(fixed, draws, end, rng)
        if suffix is not None:
            return suffix
    raise RuntimeError("sparse search exhausted; retry with a different nonce")


def _sparse(fixed, draws, end, rng):
    n = len(draws)
    # A complete first row and a short second row. Fix its endpoint so
    # we can compute the entire tail of the final loop before the head.
    keys = [0] * (STRIDE + end)
    row = list(INITIAL)
    _fill(row, keys, 0, 1, 623, INITIAL[0], rng.choices(LIMBS, k=623))
    goal = rng.getrandbits(32)
    state = _finish(row, end, goal)
    partial = [row[-1]] + [0] * n
    choices = list(LIMBS)
    rng.shuffle(choices)
    indices = [0] * (n + 1)
    i = 1
    for _ in range(1000 * n):
        if i > n:
            break
        w, target = draws[i - 1]
        j = STRIDE + i - 1
        base = (row[i] ^ mix(partial[i - 1])) + j
        prev = state[i - 1]
        m = mix2(state[623] if i == 1 else prev)
        for h in range(indices[i], len(choices)):
            value = (base + choices[h]) & MASK
            s = ((value ^ m) - i) & MASK
            word = state[i + 396] ^ twist_pair(prev, s)
            if temper(word) >> (32 - w) == target:
                keys[j] = choices[h]
                partial[i] = value
                state[i] = s
                indices[i] = h + 1
                i += 1
                break
        else:
            indices[i] = 0
            i -= 1
            if i == 0:
                return None
    else:
        return None
    keys[STRIDE + n :] = _bridge(
        partial[n], goal, row[n + 1 : end + 1], STRIDE + n, fixed, rng
    )
    return _suffix(keys, fixed)


def selectors_for_state(state):
    """Encode any freshly seeded state as 4,984 supplementary selectors.

    On little-endian CPython, use ("🎲" + suffix).encode("u32")[8::4]
    as the big-endian seed bytes. The visible character is discarded.
    """
    # Two complete passes put the final mixing loop at slot 1. Undo that
    # loop to get the target after pass two. Pass one's words are free.
    target = undo_final(state_words(state), STRIDE)
    middle = list(INITIAL)
    keys = [0] * (2 * STRIDE)

    def first(i):
        return (middle[i] - (INITIAL[i] ^ mix(middle[i - 1])) - (i - 1)) & MASK

    def fits(word):
        return max(word.to_bytes(4, "big")) < 0xF0

    # Choose slot 623 first because it feeds slot 1 in the second pass.
    # Its first-pass key can only be computed when slot 622 is chosen.
    for i in (STRIDE, *range(1, STRIDE)):
        j = STRIDE + i - 1
        # An odd stride visits all 32-bit candidates. Each affected key
        # is a permutation of the candidate, so each byte rules out 1/16
        # of the space. Even at slot 622 there are only 12 such bounds.
        for attempt in range(1 << 32):
            middle[i] = (0x9E3779B9 * (attempt + i)) & MASK
            if i == STRIDE:
                target[0] = middle[i]
            keys[j] = (target[i] - (middle[i] ^ mix(target[i - 1])) - j) & MASK
            if not fits(keys[j]):
                continue
            if i == STRIDE:
                if keys[j]:  # int.from_bytes must preserve the highest limb.
                    break
                continue
            keys[i - 1] = first(i)
            if not fits(keys[i - 1]):
                continue
            if i == STRIDE - 1:
                keys[STRIDE - 1] = first(STRIDE)
                if not fits(keys[STRIDE - 1]):
                    continue
            break
    data = b"".join(pack(">I", word) for word in reversed(keys))
    return "".join(chr(0xE0100 + byte) for byte in data)
