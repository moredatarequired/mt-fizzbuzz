"""Meet in the middle across two adjacent key columns."""

from .core import INITIAL, MASK, mix

BASE = 0xF3A08480
OFFSETS = tuple((i // 64) * 256 + i % 64 for i in range(240))
VALID = frozenset(OFFSETS)
STRIDE = 623


def advance(last, start, keys, i):
    col = []
    for r, (left, k) in enumerate(zip(last, keys)):
        start = ((start ^ mix(left)) + BASE + i - 1 + STRIDE * r + k) & MASK
        col.append(start)
    return col


def _solve(last, a, b, target, witness, i, rng):
    """Keep the endpoint of column x (i) and hit target in y (i+1).

    With x fixed, the selector offsets in y only affect low bits and
    carries. Instead, hold x3 and x7 fixed and vary the path through x.
    Its intermediate values feed multiplications in y. This gives both
    halves of y enough freedom to meet at y3.
    """
    # a and b are the unseeded words for columns x and y.
    mid = witness[2]
    end = witness[6]
    c1, c2, c3, c4, c5, c6, c7 = map(mix, last)
    d1, d2, d3, d4, d5, d6, d7 = [BASE + i - 1 + r * STRIDE for r in range(7)]
    mask = MASK
    valid = VALID
    off = OFFSETS
    choose = rng.choice
    for _ in range(2):
        keys = rng.choices(off, k=7)
        e1, e2, e3, e4, e5, e6, e7 = [
            BASE + i + r * STRIDE + k for r, k in enumerate(keys)
        ]
        e3 -= keys[2]
        table = {}
        base1 = (a ^ c1) + d1
        m3 = mix(mid)
        # Enumerate x1, x2; x3 determines k3. Save one representative
        # per high-bit bucket. The offset in y3 is still free.
        for k1 in off:
            x1 = (base1 + k1) & mask
            y1 = ((b ^ mix(x1)) + e1) & mask
            base2 = (x1 ^ c2) + d2
            for k2 in off:
                x2 = (base2 + k2) & mask
                k3 = (mid - (x2 ^ c3) - d3) & mask
                if k3 not in valid:
                    continue
                y2 = ((y1 ^ mix(x2)) + e2) & mask
                y3 = ((y2 ^ m3) + e3) & mask
                table[y3 >> 10] = (y3, k1, k2, k3)
        y6 = ((target - e7) & mask) ^ mix(end)
        base4 = (mid ^ c4) + d4
        base6 = end - d7
        # Sample x6, x5 backwards and enumerate x4 from the known x3.
        # The fifth offset must join x4 to x5 exactly.
        for _ in range(600):
            k7, k6 = choose(off), choose(off)
            x6 = ((base6 - k7) & mask) ^ c7
            x5 = ((x6 - d6 - k6) & mask) ^ c6
            y5 = ((y6 - e6) & mask) ^ mix(x6)
            y4 = ((y5 - e5) & mask) ^ mix(x5)
            for k4 in off:
                x4 = (base4 + k4) & mask
                k5 = (x5 - (x4 ^ c5) - d5) & mask
                if k5 not in valid:
                    continue
                y3 = ((y4 - e4) & mask) ^ mix(x4)
                hit = table.get(y3 >> 10)
                if hit:
                    v, k1, k2, k3 = hit
                    # Revisit the offsets of y4 and y3 for an exact join.
                    tail = (y4 - e4 + keys[3]) & mask
                    xor = mix(x4)
                    for k in off:
                        delta = (((tail - k) & mask) ^ xor) - v
                        if delta in valid:
                            break
                    else:
                        continue
                    keys[3] = k
                    keys[2] = delta
                    col = advance(last, a, (k1, k2, k3, k4, k5, k6, k7), i)
                    return col, advance(col, b, keys, i + 1)
    return None


def columns(left, targets, rng, witness):
    """Return columns 396 onward with prescribed final values from 397.

    Each stack entry contains a committed column and a provisional path
    through its successor. If a split is too restrictive, resample one
    level earlier. No future column depends on discarded keys.
    """
    stack = [(left, witness)]
    for _ in range(100 + 10 * len(targets)):
        if not stack:
            return None
        if len(stack) > len(targets):
            return [x for x, _ in stack[1:]] + [stack[-1][1]]
        i = 395 + len(stack)
        previous, witness = stack[-1]
        result = _solve(
            previous,
            INITIAL[i],
            INITIAL[i + 1],
            targets[len(stack) - 1],
            witness,
            i,
            rng,
        )
        if result is None:
            stack.pop()
        else:
            stack.append(result)
    return None
