"""Constrain successive CPython Random calls and synthesize a seed."""

from operator import index

from .core import HIGH, LOW, MASK, MATRIX, M, N, state_to_seed, twist_pair, untemper


def _short_state(draws):
    # Set unconstrained low bits of partially observed words to zero.
    t = [untemper(value << (32 - width)) for width, value in draws]
    s = [HIGH] + [0] * (N - 1)
    # From word 227 the twist reads an already updated word. Recover
    # the old adjacent bits by inverting the right shift and conditional XOR.
    for i in range(N - M, len(t)):
        x = t[i] ^ t[i - (N - M)]
        bit = x >> 31
        pair = ((x ^ (MATRIX if bit else 0)) << 1) | bit
        s[i] |= pair & HIGH
        s[i + 1] |= pair & LOW
    # Up through 396 draws, these destinations never overlap those above.
    for i in range(min(len(t), N - M)):
        s[i + M] = t[i] ^ twist_pair(s[i], s[i + 1])
    return s


def _temper_rows():
    """Input bit positions contributing to each tempered output bit."""
    from .core import temper

    basis = [temper(1 << i) for i in range(32)]
    return tuple(
        tuple(i for i, x in enumerate(basis) if (x >> b) & 1) for b in range(32)
    )


_ROWS = _temper_rows()


def _twisted_words():
    # A Python integer is a packed affine form. Bit 0 is its constant.
    # Stream words in-place, including the final wrap via updated word 0.
    words = [[0] * 31 + [1]] + [
        [1 << (32 * (i - 1) + b + 1) for b in range(32)] for i in range(1, N)
    ]
    i = 0
    while True:
        a, b, c = words[i], words[(i + 1) % N], words[(i + M) % N]
        shifted = b[1:31] + [a[31], 0]
        words[i] = [
            x ^ y ^ (b[0] if MATRIX >> j & 1 else 0)
            for j, (x, y) in enumerate(zip(shifted, c))
        ]
        yield words[i]
        i = (i + 1) % N


def _constrain(pivots, word, width, value):
    """Try a prefix of one output. Roll back the whole prefix on conflict."""
    added = []
    for bit in reversed(range(width)):
        row = (value >> bit) & 1
        for i in _ROWS[32 - width + bit]:
            row ^= word[i]
        while row > 1:
            pivot = row.bit_length() - 1
            if pivot not in pivots:
                pivots[pivot] = row
                added.append(pivot)
                break
            row ^= pivots[pivot]
        if row == 1:
            for pivot in added:
                del pivots[pivot]
            return False
    return True


def _reject(pivots, word, size):
    # Partition [size, 2**width) by the first bit greater than size-1.
    # Try the shortest prefix first to leave as many bits free as possible.
    # For size 4 this just asks for 1xx. For size 5 try 11x, then 101.
    width = size.bit_length()
    for bits in range(1, width + 1):
        prefix = ((size - 1) >> (width - bits)) + 1
        if prefix & 1 and _constrain(pivots, word, bits, prefix):
            return True
    return False


def _linear_state(draws, bounds, reject_at):
    pivots = {}
    words = enumerate(_twisted_words())
    for draw, (width, value) in enumerate(draws):
        while True:
            raw, word = next(words)
            if raw in reject_at:
                reject_at.remove(raw)
            elif _constrain(pivots, word, width, value):
                break
            if draw not in bounds or not _reject(pivots, word, bounds[draw]):
                raise ValueError(f"inconsistent MT19937 constraints at word {raw}")
    if reject_at:
        raise ValueError("rejection index past end of stream")
    # Back substitution, taking free variables as zero. bit_count was
    # added in 3.10; retain a fallback for macOS system Python 3.9.
    count = getattr(int, "bit_count", lambda x: bin(x).count("1"))  # noqa: FURB161
    answer = 1
    for pivot in sorted(pivots):
        if count(pivots[pivot] & answer) & 1:
            answer |= 1 << pivot
    return [HIGH] + [(answer >> (1 + 32 * i)) & MASK for i in range(N - 1)]


class Solver:
    """Chain expected results in execution order, then call seed().

    For _randbelow calls of up to 32 bits, try accepting immediately,
    then schedule a rejection on conflict. Larger draws require immediate
    acceptance. Supply reject_at to state() or seed() for planned retries.
    """

    def __init__(self):
        self._draws = []
        self._bounds = {}

    def getrandbits(self, k, value):
        """Require getrandbits(k) == value, including multiword draws."""
        k, value = index(k), index(value)
        if k < 0 or value < 0 or value.bit_length() > k:
            raise ValueError("value does not fit the requested bit width")
        for shift in range(0, k, 32):
            self._draws.append((min(32, k - shift), (value >> shift) & MASK))
        return self

    def randbytes(self, data):
        """Require exactly these bytes from the next randbytes call."""
        return self.getrandbits(8 * len(data), int.from_bytes(data, "little"))

    def random(self, value):
        """Require an exact multiple of 2**-53 in [0,1)."""
        num, den = value.as_integer_ratio()
        bits, rem = divmod(num << 53, den)
        if rem or not 0 <= bits < 1 << 53:
            raise ValueError("not a CPython random() result")
        return self.getrandbits(27, bits >> 26).getrandbits(26, bits & 0x3FFFFFF)

    def _randbelow(self, size, value):
        width = size.bit_length()
        if width <= 32:
            self._bounds[len(self._draws)] = size
        return self.getrandbits(width, value)

    def randrange(self, start, stop=None, step=1, *, value):
        """Require randrange(start, stop, step) == value."""
        if stop is None:
            if step != 1:
                raise TypeError("step requires stop")
            start, stop = 0, start
        start, stop, step = index(start), index(stop), index(step)
        population = range(start, stop, step)
        value = index(value)
        if value not in population:
            raise ValueError("value outside range")
        size = (stop - start + step - (1 if step > 0 else -1)) // step
        return self._randbelow(size, (value - start) // step)

    def randint(self, a, b, value):
        """Require randint(a, b) == value, including both endpoints."""
        return self.randrange(a, index(b) + 1, value=value)

    def choice(self, seq, value):
        """Require choice(seq) == value, using the first matching index."""
        return self._randbelow(len(seq), seq.index(value))

    def shuffle(self, seq, target):
        """Require shuffle(seq) to produce target, without mutating seq."""
        items = list(seq)
        if len(items) != len(target):
            raise ValueError("expected a permutation of the input")
        # Fisher-Yates fixes the tail one item at a time. Validate the
        # entire permutation before appending any draws to the plan.
        swaps = []
        for i in reversed(range(len(items))):
            j = items.index(target[i], 0, i + 1)
            items[i], items[j] = items[j], items[i]
            if i:
                swaps.append((i + 1, j))
        for size, j in swaps:
            self._randbelow(size, j)
        return self

    def state(self, *, reject_at=()):
        """Build 624 state words, forcing retries at zero-based raw word indices."""
        skips = {index(i) for i in reject_at}
        if not skips and len(self._draws) < M:
            return _short_state(self._draws)
        return _linear_state(self._draws, self._bounds, skips)

    def seed(self, *, reject_at=()):
        return state_to_seed(self.state(reject_at=reject_at))

    def selectors(self, prefix, *, nonce=0):
        """Use compact mode for small draws or dense mode for full words."""
        from .carriers import selectors_for_bits, selectors_for_bytes

        if all(w <= 3 for w, _ in self._draws):
            return selectors_for_bits(prefix, self._draws, nonce=nonce)
        data = b"".join((x << (32 - w)).to_bytes(4, "little") for w, x in self._draws)
        return selectors_for_bytes(prefix, data, nonce=nonce)
