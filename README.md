# FizzBuzz with a Mersenne Twist

Here are the visible characters in [fizzbuzz_dice.py](examples/fizzbuzz_dice.py).

```text
import random
random.seed(int.from_bytes("🎲".encode()))
print(random.randbytes(412).decode())
```

Run `python3 examples/fizzbuzz_dice.py` from the checkout and you get
FizzBuzz from 1 to 100. The file contains 4,243 invisible Unicode variation
selectors after the die. Their UTF-8 bytes are part of the integer seed.
Copying just the visible code above leaves out those bytes.

## Six standalone scripts

Use little-endian CPython 3.11+ with a UTF-8 terminal. Each script uses only
the standard library. For example, run `python3 examples/magic_show.py`.

| Script | Lines | Selectors | What happens |
| --- | ---: | ---: | --- |
| [fizzbuzz_class.py](examples/fizzbuzz_class.py) | 4 | 4,242 | A class seeds from its own `__qualname__`. No emoji or string literals. |
| [fizzbuzz_dice.py](examples/fizzbuzz_dice.py) | 3 | 4,243 | One die, one call to `randbytes(412)`, no Fizz or Buzz in the source. |
| [fizzbuzz_choice.py](examples/fizzbuzz_choice.py) | 4 | 728 | Each of 100 calls to `choice` selects the right answer from four possibilities. |
| [fizzbuzz_6666.py](examples/fizzbuzz_6666.py) | 4 | 4,984 | The same four choices stay correct through 6,666. |
| [magic_show.py](examples/magic_show.py) | 14 | 4,984 | One seed controls two shuffles, 364 coin flips, six die rolls and 1,000 FizzBuzz choices. |
| [pie_to_pi.py](examples/pie_to_pi.py) | 2 | 2 | A pie seeds `Random` directly and the next two bytes spell π. |

The first three scripts print the same 413 bytes, including the final newline.
In the magic show, the first shuffle scrambles a 52-card deck. The second
restores it to 1 through 52. The coin flips draw a six-pip die in a 26 × 14
grid, then every roll lands on six.

The pie uses CPython's default version 2 string seeding, which appends a
SHA-512 digest to the UTF-8 bytes before converting them to an integer.
The generator tries suffixes in order and finds `🥧\U000e011a\U000e0107`.

## Rebuild and test

```sh
python3 generate.py
python3 generate.py --only fizzbuzz_6666 magic_show
python3 generate.py --portable --output build/portable
python3 -m pytest -q
```

The generator targets `examples/` by default. Use `--portable` for CPython
3.9 and 3.10. It declares UTF-8 for older tokenizers and supplies the byte
order explicitly. The class example uses `big.__name__` to stay free of
string literals. The UTF-32 examples still require little-endian hardware.

Run the tests with CPython 3.11+ and pytest. They regenerate the scripts,
check the hidden code points and selector counts, run the files in isolated
interpreters and compare every output byte.

## Plan a stream

```python
from random import Random
from mt_smuggle import Solver, state_to_seed

deck = [1, 2, 3, 4]
plan = (
    Solver()
    .shuffle(deck, [3, 1, 4, 2])
    .choice("abc", "b")
    .randint(1, 6, 6)
    .random(0.25)
    .randbytes(b"hello")
)
rng = Random(plan.seed())
rng.shuffle(deck)
assert deck == [3, 1, 4, 2]
assert rng.choice("abc") == "b"
assert rng.randint(1, 6) == 6
assert rng.random() == 0.25
assert rng.randbytes(5) == b"hello"

state = Random(123).getstate()
assert Random(state_to_seed(state)).getstate() == state
```

`Solver` records calls in order. Its `shuffle` helper works backwards from
the target permutation, fixing one position per Fisher–Yates swap without
mutating the input. A `random()` target must be an exact multiple of 2⁻⁵³
in [0, 1). For up to 396 words without planned retries, the solver directly
inverts part of the twist. Longer streams use packed GF(2) equations.

### Why 6,666 choices work

For four options CPython requests three bits and retries values 4 through 7.
The accepted index 2 requires `010`, for example. A retry only requires
`1xx`, leaving two bits unconstrained. Asking for immediate acceptance on
every call leads to a conflict at choice 6,241.

For `choice`, `shuffle`, `randrange` and `randint` taking up to 32 bits per
draw, the solver tries to accept each target. If that conflicts with earlier
equations, it rolls back that attempt and tries to force a rejection.
Larger draws require immediate acceptance. This greedy strategy can fail,
in which case the solver raises `ValueError`. To change the schedule, pass
zero-based raw word positions to `state(reject_at=...)` or `seed(reject_at=...)`.

The long example plans three extra skips at positions 6,213, 6,237 and
6,825. The solver adds 182 more, giving 6,666 accepted choices in 6,851
raw draws. This is one working schedule, with no claim of maximality.

## Encode any freshly seeded state

```python
from random import Random
from mt_smuggle import selectors_for_state

state = Random(123).getstate()
die = "🎲" + selectors_for_state(state)
seed = int.from_bytes(die.encode("u32")[8::4], "big")
assert Random(seed).getstate() == state
```

Both `state_to_seed` and `selectors_for_state` accept 624 words, the internal
625-item tuple or a fresh `Random.getstate()` result. The first word is fixed
at `0x80000000`, leaving 623 × 32 = 19,936 freely chosen bits.

The UTF-32 encoder undoes the final mixing loop and uses two complete
passes of 623 key words. It chooses the intermediate words so every key
byte is below `0xF0`. Each byte maps to U+E0100 plus its value, so all
4,984 characters lie in the assigned U+E0100–U+E01EF range. The shorter
U+FE00–U+FE0F selectors are unnecessary. On a little-endian machine,
`[8::4]` skips the UTF-32 byte order mark and die, then reads the low
byte of each selector.

## Make a UTF-8 seed

```python
from random import Random
from mt_smuggle import selectors_for_bytes, selectors_for_bits

prefix = "🎲"
suffix = selectors_for_bytes(prefix, b"hello")
rng = Random(int.from_bytes((prefix + suffix).encode(), "big"))
assert rng.randbytes(5) == b"hello"

suffix = selectors_for_bits(prefix, [(3, 2), (3, 0)])
rng = Random(int.from_bytes((prefix + suffix).encode(), "big"))
assert [rng.choice("abcd") for _ in range(2)] == ["c", "a"]
```

`plan.selectors(prefix)` also works for mixed calls within these limits.

* Use a nonempty prefix with a UTF-8 length divisible by four and a
  nonzero first 32-bit limb.
* Dense mode supports 220 words (880 bytes) with a four- or eight-byte
  prefix. Each additional four prefix bytes costs one word.
* Compact mode supports up to 227 draws of one to three bits. Its draw
  count plus prefix limb count must be at most 391.
* The searches use a local deterministic RNG. If a bounded search runs
  out of attempts, supply a different integer `nonce`.

### How the search works

The integer's least significant limb is the last selector, so the
visible prefix is the final part of the key consumed by `init_by_array`.
Each pass visits slots 1 through 623. At a wrap, the next pass reads
the preceding pass's updated slot 623 as slot zero.

For 412 bytes, six complete passes and 506 steps of a seventh give 4,244
key words. Fixing the endpoint at 506 lets us run the final mixing loop
from 507 around to 396. Inverting the twist and final mixing gives targets
for slots 397 through 499.

A single column has limited reach because the selector offsets vary
only in the low ten bits. The search in [columns.py](mt_smuggle/columns.py)
revisits two adjacent columns together. It preserves the first column's
endpoint while varying intermediate values that get multiplied in the next
column. A forward table and a backward search meet at pass three. Finally,
each row uses five free selector positions to join the solved region to its
fixed endpoint, with any prefix limbs imposed at the end of the last row.

Compact mode uses one complete pass and a short second pass. It fixes the
second endpoint, computes the tail of the final state, and backtracks over
the head one draw at a time. For four choices, CPython asks for three bits,
so targeting indices 0 through 3 avoids all rejection draws.
