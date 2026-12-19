# FizzBuzz with a Mersenne Twist

[Try the three live pastes](README.md) · [Use the library](#use-the-library) · [Regenerate the examples](#regenerate-the-examples)

Suppose you want the first three guesses to be `1`, `2`, `Fizz`. In the four-item tuple those are indices 0, 0, 1, and CPython will give you those if the first three words out of its generator start with `000`, `000`, `001`. That still leaves 29 bits per word to play with.

The generator in this repo works from right to left along this pipeline:

```text
Unicode text → integer seed → 624 state words → random bits → Python results
```

Only the text and the calls on the right end up in the examples; each runs standalone using only the standard library. The pie example takes a shortcut.

## Six standalone scripts

| Example | Lines | Selectors | What to watch for |
| --- | ---: | ---: | --- |
| [🥧 Pie to π](examples/pie_to_pi.py) | 2 | 2 | A string seed makes two random bytes spell π. |
| [🍺 Lucky Guess](examples/fizzbuzz_choice.py) | 4 | 728 | One hundred correct choices. The entire UTF-8 string goes straight into the integer. |
| [🍺 6,666 guesses](examples/fizzbuzz_6666.py) | 4 | 4,984 | The same four choices, with 185 invisible retries inside `choice`. |
| [🎩 Magic Show](examples/magic_show.py) | 14 | 4,984 | Two shuffles, 364 coin flips, six sixes, then FizzBuzz through 1,000. |
| [🎲 Dice](examples/fizzbuzz_dice.py) | 3 | 4,243 | One `randbytes(412)` supplies the entire FizzBuzz text. |
| [class fizzbuzz](examples/fizzbuzz_class.py) | 4 | 4,242 | The seed is the class’s own name. No emoji or string literal. |

Lucky Guess, Dice, and the class all print the same 413 bytes (including the newline added by `print`). The hat's first shuffle follows a permutation chosen at build time with `Random(514)`, and the second shuffle puts the deck back in order. Each coin flip picks either a space or a block in a 26 × 14 picture.

## The pie takes 6,248 pairs

CPython's [version 2 string seeding](https://github.com/python/cpython/blob/3.15/Lib/random.py) encodes the string as UTF-8, appends the SHA-512 digest of those bytes, and reads the whole thing as a big-endian integer. For just two bytes of output, brute-forcing strings is cheap. [`pie_seed()`](generate.py) checks the bare pie, then 240 single selectors, then pairs in code point order. Pair number `26 × 240 + 7 + 1 = 6,248` wins. Here it is with the invisible characters written out:

```python
from random import Random

pie = "🥧\U000e011a\U000e0107"
assert Random(pie).randbytes(2) == b"\xcf\x80" == "π".encode()
```

The other five examples pass integers to `seed`, which lets us directly choose the 32-bit words CPython feeds into the Mersenne Twister.

## From Python calls to bits

The [`Solver`](mt_smuggle/solver.py) works out which `(width, value)` pairs (each fixing the **high** bits of one output word) each request turns into.

* `getrandbits(k)` fills in the result from the least significant word up (any final partial word uses its high bits), and using 0 bits consumes 0 words.
* `randbytes(n)` is just `getrandbits(8*n)` written out in little-endian.
* `random()` takes 27 bits from one word and 26 from the next to produce `(a * 2**26 + b) / 2**53`, so only exact multiples of 2⁻⁵³ in [0, 1) are representable.
* `choice`, `randrange`, and `randint` need an index below some bound `n`; CPython draws `n.bit_length()` bits and retries whenever the result is ≥ `n`.
* `shuffle` locks in the last position first. For target position `i`, we find the desired item at index `j` in the remaining prefix, request index `j` below `i + 1`, swap it in a working copy, and walk backward toward the front.

### Inverting the first 396 words

Call the freshly seeded state `S` and the first twisted state `T`, where all words are unsigned 32-bit integers. Below are the equations (using Python's bit operators) that [CPython implements](https://github.com/python/cpython/blob/3.15/Modules/_randommodule.c) when updating the array in place:

```text
z(a,b) = (a & 0x80000000) | (b & 0x7fffffff)
P(a,b) = (z(a,b) >> 1) ^ (0x9908b0df if b & 1 else 0)

T[i] = S[i+397] ^ P(S[i], S[i+1])   for i = 0..226
T[i] = T[i-227] ^ P(S[i], S[i+1])   for i = 227..622
T[623] = T[396] ^ P(S[623], T[0])
```

Each output is a tempered `T[i]`. Tempering applies four XOR steps with shifted copies of the word: right 11, left 7 masked by `0x9d2c5680`, left 15 masked by `0xefc60000`, and right 18. Since each step is triangular in the bits, you can invert it one slice at a time (for a right shift the high bits survive so you recover them first and work down, while for a left shift you start from the low end). Inverting those four steps in reverse order gives [`untemper`](mt_smuggle/core.py).

For up to 396 words with no scheduled skips, we pad any unspecified output bits with zeros and untemper. For each requested `i ≥ 227`, we compute `x = T[i] ^ T[i-227]`. The high bit of `x` tells us the lost low bit of `z`, because the right shift clears the high bit and only the conditional XOR can set it. Undoing the XOR, shifting left, and restoring that low bit recovers one bit of `S[i]` and 31 bits of `S[i+1]`.

From there, we solve the first equation for each required `S[i+397]`. Since the previous step wrote at most through slot 396, those slots are still untouched. At 397 draws, the two regions begin to overlap.

### Longer streams and the 19,936-bit ceiling

Since twist and temper only use shifts, fixed masks, and XOR, every output bit is a linear combination (over GF(2), where addition is XOR) of the initial state bits. Fresh seeding fixes `S[0] = 0x80000000`, leaving **623 × 32 = 19,936** free variables. That's a ceiling on independent equations for a fixed draw schedule, not a hard limit on total output length.

The solver represents each equation as a single Python int: bit 0 holds the constant, and bits 1 through 19,936 indicate which variables participate. We initialize each free state bit as a distinct power of two, and twist the bitmasks in place. For each requested output bit, we XOR together the bitmasks selected by tempering, and XOR the target bit into the constant:

1. Pick the highest set variable as the pivot. If a row already owns that pivot, XOR that row away and keep reducing; otherwise, store this row.
2. A row that reduces to zero carries no new information. A row that reduces to one means `0 = 1`, so we roll back every pivot added for that attempted draw.
3. Once all draws are processed, set any remaining free variables to zero, and back-substitute the pivots (in ascending order), where the parity of `row & answer` gives each bit.

### How to get 6,666 guesses right

With four options, CPython actually draws **three** bits: index 2 needs `010`, and any `1xx` triggers a rejection and retry. Each retry only costs one bit equation, and shifts the next guess onto a fresh word.

If you insist on immediate acceptance every time, the solver first hits a contradiction at guess 6,241 (after 18,720 independent equations). Normally it tries the target value first, falling back to a rejection on conflict; for other bounds, it picks the shortest available rejection prefix first (for five options, `11x` and `101` cover every rejected index).

For the long beer, [the generator](generate.py) also forces rejections at (0-based) **raw word** positions 6,213, 6,237, and 6,825, and the greedy solver adds another 182. Those 6,851 words produce `6,666 × 3 + 185 = 20,183` bit equations, whose rank is exactly 19,936 (i.e., the extra 247 equations happen to agree with earlier ones). This schedule gets us to 6,666 without claiming that 6,666 is the theoretical maximum.

## From a fresh state back to an integer

[`state_to_seed`](mt_smuggle/core.py) inverts CPython's `init_by_array` in O(624) word operations, returning **one** seed that yields a given fresh state (there are plenty of other seeds that map to the same state).

All arithmetic below wraps modulo 2³². CPython splits the integer into 32-bit limbs, least significant first, as `K[0], K[1], ...`, starting from:

```text
A[0] = 19650218
A[i] = 1812433253 * (A[i-1] ^ (A[i-1] >> 30)) + i
F(x) = 1664525    * (x ^ (x >> 30))
G(x) = 1566083941 * (x ^ (x >> 30))
```

The first loop walks slots 1 through 623 cyclically for `max(624, len(K))` steps, while the key index `j` starts at zero and wraps around the key; whenever the state index wraps, slot 623 acts as the left neighbor of slot 1. The second loop picks up at the next slot and runs for 623 steps, after which CPython overwrites slot zero with `0x80000000`.

```text
key loop       new = (old ^ F(left)) + K[j] + j
final loop     new = (old ^ G(left)) - i
```

If we choose a key with exactly 624 limbs, the key loop visits `1..623, 1` and the final loop visits `2..623, 1`. We undo the final loop in reverse order via `old = (new + i) ^ G(left)` -- each left neighbor still holds the exact value it had during that step. Call the resulting array `P`.

Because slot 1 was written twice in the key loop, we fix the last limb to 1 (ensuring the integer keeps all 624 limbs), which means the first visit to slot 1 must have produced `(P[1] - 624) ^ F(P[623])`. Replacing `P[1]` with that intermediate value lets us walk forward once from `left = A[0]` and read off `K[0]` through `K[622]` directly:

```text
K[i-1] = P[i] - (A[i] ^ F(left)) - (i-1)
left   = P[i]
```

Pack those limbs in little-endian order and we have our integer seed. The remaining problem is making that seed look like a single character.

## Invisible ink, three ways

Unicode defines 16 variation selectors in the range U+FE00–U+FE0F, and another 240 in the range U+E0100–U+E01EF. In all these examples I'm using the second range, where each selector is 4 bytes in UTF-8 and 1 code unit in UTF-32. If you run `ascii(text)` you can see every code point; they're pure data.

### UTF-32 for any fresh state

The long beer and the top hat use [`selectors_for_state`](mt_smuggle/carriers.py). For any byte `b < 0xF0`, we can map it cleanly to `chr(0xE0100 + b)`. To ensure that **every** byte of the seed is `< 0xF0`, we do two full passes of 623 limbs, and undo the final loop ending at slot 623; call that `P` and call the (freely chosen) first pass `B`:

```text
K[i-1]   = B[i] - (A[i] ^ F(B[i-1])) - (i-1)
K[622+i] = P[i] - (B[i] ^ F(P[i-1])) - (622+i)
```

where `B[0] = A[0]` and `P[0] = B[623]`. We choose `B[623]` first to fix the wrap and ensure a non-zero top limb, and then choose `B[1..622]` in order, checking both keys that are affected (at 622 we also check the deferred first-pass key for 623).

Each affected key is a permutation of the candidate word -- `F` is invertible because its multiplier is odd and its xorshift is a self-inverse -- and each 1-byte constraint rules out 1/16 of candidates, while even the final step only imposes 12 byte restrictions, which rules out at most 12/16 of the space by the union bound. Stepping through candidates with an odd stride covers the entire word space.

Writing out the resulting integer in big-endian order maps its **2 × 623 × 4 = 4,984** bytes directly to selectors. On little-endian CPython, `.encode("u32")[8::4]` skips the 4-byte BOM and the 4-byte emoji, pulling out the low byte of each selector. Because we skip the emoji, any single-code-point visible character is interchangeable here.

### UTF-8 with no decoder

In Lucky Guess, Dice, and the class example, `int.from_bytes(text.encode())` takes **all** the UTF-8 bytes (including the visible prefix), so changing the beer changes the seed. Reading the big-endian integer from its least-significant limb puts the last selector first, and the visible prefix last.

For selector index `t = 0..239`, its big-endian UTF-8 limb is:

```text
0xf3a08480 + 256 * (t // 64) + (t % 64)
```

Think of the key loop as rows of 623 updates; each cell depends on the cell above it, the updated cell to its left, and a legal selector limb. If we choose the endpoint of a row ahead of time, we break its dependency on the next row. To bridge a solved region to that endpoint, we undo any fixed prefix limbs, leave 5 free cells, precompute all 240² forward pairs, and search backwards through triples until we hit the same middle value (reversing 1 step uses the modular inverse of 1664525 followed by the self-inverse xorshift).

In **compact mode** (when we only need a few high bits per output word), we fill in one row, choose the endpoint of the second row, and compute the tail of the final loop. Starting from draw `i = 1`, we try selectors for slot `i` until the tempered word `S[i+396] ^ P(S[i-1], S[i])` matches the target prefix (backtracking if necessary), and then close the row with the 5-cell join. For the beer, `623 + 100 + 5 + 1 = 729` limbs (including the beer itself) means **728 selectors**, and all 100 choices accept on the first try.

### Dense mode and the adjacent-column meet-in-the-middle search

Dice and the class example require full 32-bit output words. With 412 bytes, we have six full rows plus 506 cells of a seventh row, for 4,244 limbs. We fix the endpoint at 506, and choose a provisional path through column 396, allowing us to loop the final time from 507 around to 396. From there we can untemper the 103 outputs, solve the first twist equation for state slots 397 through 499, and unmix the final steps to get the necessary column endpoints.

Since a selector only varies in its low 10 bits, reaching arbitrary 32-bit endpoints requires working with two adjacent columns at a time. [`columns.py`](mt_smuggle/columns.py) solves adjacent columns `x` and `y` together, because changing the path through `x` feeds new values through the multiplication in `F` at every row of `y`:

1. Fix `x₃` and `x₇` from a known path, enumerate the first two offsets of `x`, derive the third, and store legal paths in a table keyed by the top 22 bits of the provisional `y₃`.
2. Work backwards from `x₇` and the target `y₇`, sampling the last two offsets of `x`, enumerating the fourth, and checking if the fifth connects.
3. On a table hit, adjust the third and fourth offsets of `y` to get an exact match, commit `x`, and propagate `y` as the next known path (backtracking if any split fails).

Each row ends with the same 5-cell join. The die consumes 1 limb, leaving 4,243 selectors; the class name consumes 2 limbs, saving 1 selector.

### A seed in a class name

Python [allows `XID_Continue` characters after the first character of an identifier](https://docs.python.org/3/reference/lexical_analysis.html#names), and these variation selectors qualify and survive NFKC normalization. What looks like `class fizzbuzz:` actually has 4,242 invisible characters before the colon. Inside a top-level class body, `__qualname__` already contains the full identifier, so encoding it produces the exact UTF-8 seed without a single string literal.

## Use the library

From the repo root, record the `random` calls you will make (in the exact order you plan to make them; if you're planning a shuffle, your input list will be left untouched):

```python
from random import Random
from mt_smuggle import Solver, state_to_seed

deck = [1, 2, 3, 4]
plan = (
    Solver()
    .shuffle(deck, [3, 1, 4, 2])
    .choice("abc", "b")
    .randint(1, 6, 6)
    .randrange(0, 10, 2, value=8)
    .random(0.25)
    .getrandbits(5, 17)
    .randbytes(b"hello")
)
rng = Random(plan.seed())
rng.shuffle(deck)
assert deck == [3, 1, 4, 2]
assert rng.choice("abc") == "b"
assert rng.randint(1, 6) == 6
assert rng.randrange(0, 10, 2) == 8
assert rng.random() == 0.25
assert rng.getrandbits(5) == 17
assert rng.randbytes(5) == b"hello"

state = Random(123).getstate()
assert Random(state_to_seed(state)).getstate() == state
```

The 624 state words are returned by `plan.state()`. Both `plan.state()` and `plan.seed()` accept `reject_at=()` for any draws you've planned to retry (only bounded draws up to 32 bits support retries). The greedy strategy may raise a `ValueError` if it runs out of consistent choices (in that case, a different retry schedule may still work).

Both `state_to_seed` and `selectors_for_state` accept either 624 words, the internal 625-item tuple (ending in index 624), or a fresh `Random.getstate()` tuple (the separate Gaussian cache is ignored):

```python
from random import Random
from mt_smuggle import selectors_for_state

state = Random(123).getstate()
hat = "🎩" + selectors_for_state(state)
seed = int.from_bytes(hat.encode("u32")[8::4], "big")
assert Random(seed).getstate() == state
```

To seed directly with UTF-8, just prepend the same prefix you passed to the helper:

```python
from random import Random
from mt_smuggle import selectors_for_bits, selectors_for_bytes

prefix = "🍺"
suffix = selectors_for_bits(prefix, [(3, 2), (3, 0)])
rng = Random(int.from_bytes((prefix + suffix).encode(), "big"))
assert [rng.choice("abcd") for _ in range(2)] == ["c", "a"]

suffix = selectors_for_bytes(prefix, b"hello")
rng = Random(int.from_bytes((prefix + suffix).encode(), "big"))
assert rng.randbytes(5) == b"hello"
```

`plan.selectors(prefix)` will choose compact mode whenever every draw uses at most 3 bits, and will fall back to 1 dense word per draw otherwise. Both assume immediate acceptance and perform a local deterministic search; if a bounded search raises a `RuntimeError`, pass a different integer `nonce`.

* Use a non-empty prefix whose UTF-8 byte length is divisible by 4, and whose first 32-bit limb is non-zero.
* Compact mode supports up to 227 draws of 1-3 bits, with draw count + prefix limb count <= 391.
* Dense mode supports 220 words (880 bytes) with a 4- or 8-byte prefix; each additional 4 bytes of prefix costs 1 word.

## Regenerate the examples

Use little-endian CPython 3.11+ and a UTF-8 terminal to get the checked-in files. By default, [`generate.py`](generate.py) will write to `examples/`:

```sh
python3 generate.py
python3 generate.py --only fizzbuzz_6666 magic_show
python3 generate.py --portable --output build/portable
python3 -m pytest -q
ruff check
```

For CPython 3.9 and 3.10, `--portable` adds a UTF-8 encoding comment (for older tokenizers) and passes the byte order explicitly (the class example uses `big.__name__` to avoid a string literal). The UTF-32 examples still require little-endian hardware.

Whenever you change a featured example, copy its full generated source into the matching [README](README.md) code fence. The test suite checks that these three blocks match the files (byte-for-byte), runs each paste in an isolated interpreter, and re-generates both versions of all six scripts to verify their full output (including the spaces in the picture).
