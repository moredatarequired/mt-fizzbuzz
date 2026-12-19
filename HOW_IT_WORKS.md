# FizzBuzz with a Mersenne Twist

[Try the three live pastes](README.md) · [Use the library](#use-the-library) · [Regenerate the examples](#regenerate-the-examples)

Suppose you want the first three guesses to be `1`, `2`, `Fizz`. In the
four-item tuple those are indices 0, 0, 1. CPython will oblige if the
first three words out of its generator start with `000`, `000`, `001`.
That leaves 29 bits per word to play with.

The generator in this repo works from right to left along this path.

```text
Unicode text → integer seed → 624 state words → random bits → Python results
```

Only the text and the calls on the right go into the examples. Each runs
on its own with the standard library. The pie takes a shortcut.

## Six standalone scripts

| Example | Lines | Selectors | What to watch for |
| --- | ---: | ---: | --- |
| [🥧 Pie to π](examples/pie_to_pi.py) | 2 | 2 | A string seed makes two random bytes spell π. |
| [🍺 Lucky Guess](examples/fizzbuzz_choice.py) | 4 | 728 | One hundred correct choices. The entire UTF-8 string goes straight into the integer. |
| [🍺 6,666 guesses](examples/fizzbuzz_6666.py) | 4 | 4,984 | The same four choices, with 185 invisible retries inside `choice`. |
| [🎩 Magic Show](examples/magic_show.py) | 14 | 4,984 | Two shuffles, 364 coin flips, six sixes, then FizzBuzz through 1,000. |
| [🎲 Dice](examples/fizzbuzz_dice.py) | 3 | 4,243 | One `randbytes(412)` supplies the entire FizzBuzz text. |
| [class fizzbuzz](examples/fizzbuzz_class.py) | 4 | 4,242 | The seed is the class’s own name. No emoji or string literal. |

Lucky Guess, Dice and the class print the same 413 bytes, including the
newline added by `print`. The hat’s first shuffle follows a permutation
chosen at build time with `Random(514)`. The next shuffle restores the deck.
Each coin picks a space or a block in a 26 × 14 picture.

## The pie takes 6,248 pairs

CPython’s [version 2 string seeding](https://github.com/python/cpython/blob/3.15/Lib/random.py)
encodes the string as UTF-8, appends the SHA-512 digest of those bytes and
reads the result as a big-endian integer. For two bytes of output, simply
trying strings is cheap. [`pie_seed()`](generate.py) tries the bare pie, then
240 single selectors, then pairs in code point order. Pair number
`26 × 240 + 7 + 1 = 6,248` wins. Here it is with the invisible ink exposed.

```python
from random import Random

pie = "🥧\U000e011a\U000e0107"
assert Random(pie).randbytes(2) == b"\xcf\x80" == "π".encode()
```

The other five examples pass integers to `seed`. That lets us choose the
individual 32-bit words CPython feeds to the Mersenne Twister.

## From Python calls to bits

[`Solver`](mt_smuggle/solver.py) translates each request into a list of
`(width, value)` pairs. Each pair fixes the **high** bits of one output word.

* `getrandbits(k)` fills the result from the least significant word up.
  A final partial word uses its high bits. Zero bits cost zero words.
* `randbytes(n)` is `getrandbits(8*n)` written in little-endian order.
* `random()` takes 27 bits from one word and 26 from the next. The result
  is `(a * 2**26 + b) / 2**53`, so only exact multiples of 2⁻⁵³ in [0, 1) work.
* `choice`, `randrange` and `randint` need an index below a bound `n`.
  CPython draws `n.bit_length()` bits and retries while the index is ≥ `n`.
* `shuffle` fixes the last position first. For target position `i`, find
  its desired item at `j` in the still-active prefix, request index `j`
  below `i + 1`, swap in a working copy and continue towards the front.

### Inverting the first 396 words

Let `S` be the freshly seeded state and `T` the first twisted state. All
words are unsigned 32-bit integers. The equations below use Python’s bit
operators. [CPython’s implementation](https://github.com/python/cpython/blob/3.15/Modules/_randommodule.c)
updates the array in place.

```text
z(a,b) = (a & 0x80000000) | (b & 0x7fffffff)
P(a,b) = (z(a,b) >> 1) ^ (0x9908b0df if b & 1 else 0)

T[i] = S[i+397] ^ P(S[i], S[i+1])   for i = 0..226
T[i] = T[i-227] ^ P(S[i], S[i+1])   for i = 227..622
T[623] = T[396] ^ P(S[623], T[0])
```

Each output is a tempered `T[i]`. The four steps are XORs with shifted
copies of the word, using shifts right 11, left 7 masked by `0x9d2c5680`,
left 15 masked by `0xefc60000`, then right 18. Each is triangular in the
bits. For a right shift the high bits survive, so recover them first and
work downwards. For a left shift start at the low end. Reverse the step
order to get [`untemper`](mt_smuggle/core.py).

For at most 396 words with no scheduled skips, fill unspecified output
bits with zeros and untemper. For each requested `i ≥ 227`, compute
`x = T[i] ^ T[i-227]`. The high bit of `x` gives the lost low bit of
`z`, since the shift cleared the high bit and the conditional XOR can
set it. Undo the XOR, shift left and put the low bit back. This recovers
one bit of `S[i]` and 31 of `S[i+1]`.

Now solve the first equation for each required `S[i+397]`. The earlier
step wrote at most through slot 396, so these destinations are free.
At 397 draws the two regions start to overlap.

### Longer streams and the 19,936-bit ceiling

The twist and temper operations use shifts, fixed masks and XOR. Over
GF(2), where addition is XOR, each output bit is a linear combination of
state bits. Fresh seeding fixes `S[0] = 0x80000000`. That leaves
**623 × 32 = 19,936** variables. This is a ceiling on independent
equations for a fixed draw schedule, not a limit on output length.

The solver represents each equation as a single Python integer. Bit zero
holds the constant and bits 1 through 19,936 select variables. Start each
free state bit as a different power of two and twist those forms in place.
For each requested bit, XOR together the forms selected by tempering and
XOR the desired bit into the constant.

1. Use the highest set variable as the pivot. If it already has a row,
   XOR that row away and repeat. Otherwise save this row.
2. A row reduced to zero adds no information. A row reduced to one says
   `0 = 1`. Roll back every pivot added for that attempted draw.
3. After the last draw, set free variables to zero and solve pivots in
   ascending order. The parity of `row & answer` gives the next bit.

### How to get 6,666 guesses right

For four options CPython requests **three** bits. Index 2 needs `010`,
but any `1xx` forces a retry. A retry costs just one equation and moves
the next guess to a different word.

Demanding immediate acceptance first fails at guess 6,241, after 18,720
independent equations. The solver normally tries the desired value,
then tries a rejection on conflict. For other bounds it uses the shortest
available rejection prefix first. With five options, for example, `11x`
and `101` cover all rejected indices.

For the long beer, [the generator](generate.py) also forces rejections at
zero-based **raw word** positions 6,213, 6,237 and 6,825. The greedy
solver adds 182 more. The resulting 6,851 words impose
`6,666 × 3 + 185 = 20,183` bit equations. Their rank is exactly 19,936.
The other 247 equations agree with earlier ones. This schedule works
without claiming 6,666 is the maximum.

## From a fresh state back to an integer

[`state_to_seed`](mt_smuggle/core.py) inverts CPython’s `init_by_array`
in O(624) word operations. It finds **one** seed for a specified fresh
state. Many seeds can lead to that same state.

All arithmetic below wraps modulo 2³². CPython reads the integer’s
32-bit limbs least significant first as `K[0], K[1], ...`. It starts with

```text
A[0] = 19650218
A[i] = 1812433253 * (A[i-1] ^ (A[i-1] >> 30)) + i
F(x) = 1664525    * (x ^ (x >> 30))
G(x) = 1566083941 * (x ^ (x >> 30))
```

The first loop visits slots 1 through 623 cyclically for the larger of
624 and the key length. The key index `j` starts at zero and cycles
through the key. At a wrap, slot 623 becomes the left neighbor of slot 1.
The second loop continues at the next slot for 623 steps. Finally CPython
overwrites slot zero with `0x80000000`.

```text
key loop       new = (old ^ F(left)) + K[j] + j
final loop     new = (old ^ G(left)) - i
```

Choose exactly 624 limbs. The key loop visits `1..623, 1` and the final
loop visits `2..623, 1`. Undo the latter in reverse order with
`old = (new + i) ^ G(left)`. Each left neighbor still has the value
used at that step. Call the recovered array `P`.

Slot 1 was written twice in the key loop. Fix the last limb to 1 so the
integer retains all 624 limbs. The first visit to slot 1 must then have
produced `(P[1] - 624) ^ F(P[623])`. Substitute that intermediate value
for `P[1]`. Walk forward once, starting with `left = A[0]`, and read off

```text
K[i-1] = P[i] - (A[i] ^ F(left)) - (i-1)
left   = P[i]
```

Pack the limbs little-endian and the integer is ready. The remaining
challenge is getting a seed to look like one character.

## Invisible ink, three ways

Unicode has 16 variation selectors in U+FE00–U+FE0F and 240 more in
U+E0100–U+E01EF. The examples use the latter set. Each takes four UTF-8
bytes and one UTF-32 code unit. Inspect a string with `ascii(text)` to see
every code point. The selectors hold data only.

### UTF-32 for any fresh state

The long beer and the hat use [`selectors_for_state`](mt_smuggle/carriers.py).
A byte `b < 0xF0` fits in `chr(0xE0100 + b)`. To make **every** byte fit,
take two full passes of 623 limbs and undo the final loop ending at slot
623. Call the result `P` and the freely chosen first pass `B`.

```text
K[i-1]   = B[i] - (A[i] ^ F(B[i-1])) - (i-1)
K[622+i] = P[i] - (B[i] ^ F(P[i-1])) - (622+i)
```

Here `B[0] = A[0]` and `P[0] = B[623]`. Choose `B[623]` first to fix
the wrap and require a nonzero highest limb. Then choose `B[1..622]`
in order, checking both affected keys. At 622 also check the deferred
first-pass key for 623.

Each affected key is a permutation of the candidate word. In particular,
`F` is invertible because its multiplier is odd and its XOR shift undoes
itself. Each byte restriction excludes 1/16 of candidates. Even the
last step has only 12 restrictions, excluding at most 12/16 by the union
bound. Trying candidates with an odd stride visits the entire word space.

Write the integer big-endian and map its **2 × 623 × 4 = 4,984** bytes to
selectors. On little-endian CPython, `.encode("u32")[8::4]` skips the
four-byte byte order mark and the four-byte emoji, then takes each
selector’s low byte. Here the visible emoji is interchangeable.

### UTF-8 with no decoder

In Lucky Guess, Dice and the class, `int.from_bytes(text.encode())`
takes **all** the UTF-8 bytes, visible prefix included. Changing the beer
by hand changes the seed. Reading the big-endian integer from its least
significant limb puts the last selector first and the prefix last.

For selector number `t = 0..239`, its big-endian UTF-8 limb is

```text
0xf3a08480 + 256 * (t // 64) + (t % 64)
```

Arrange the key loop in rows of 623 updates. Each cell depends on the
value above, the updated cell to its left and a legal limb. Pick the
endpoint of a row in advance to break the dependency on the next row.
To join a solved region to that endpoint, undo any fixed prefix limbs,
then reserve five free cells. Store all 240² forward pairs and search
backwards through triples for the same middle value. Reversing a step
uses the modular inverse of 1664525 followed by the self-inverse XOR shift.

**Compact mode** needs only a few high bits per word. Fill one row,
pick the second row’s endpoint and compute the tail of the final loop.
For draw `i` starting at 1, try selectors for slot `i` until the tempered
word `S[i+396] ^ P(S[i-1], S[i])` has the right prefix, using the twist
function above. Backtrack if necessary. The five-cell join closes the
row. For the beer, `623 + 100 + 5 + 1 = 729` limbs include the beer
itself, leaving **728 selectors**. All 100 choices accept immediately.

### Dense mode and the adjacent-column meet-in-the-middle search

Dice and the class need complete words. For 412 bytes, six full rows and
506 cells of a seventh give 4,244 limbs. Fix the endpoint at 506 and
a provisional path through column 396. The final loop can now run from
507 around to 396. Untemper the 103 outputs, solve the first twist
equation for state slots 397 through 499, then undo their final mixing
steps to obtain the required column endpoints.

A selector’s offset varies only in the low ten bits. To reach arbitrary
32-bit endpoints, [`columns.py`](mt_smuggle/columns.py) solves adjacent
columns `x` and `y` together. Changing the path through `x` feeds new
values through the multiplication in `F` at every row of `y`.

1. Keep `x₃` and `x₇` from a known path. Enumerate the first two offsets
   of `x` and derive the third. Keep legal paths in a table indexed by
   the top 22 bits of the provisional `y₃`.
2. Work backwards from `x₇` and the desired `y₇`, sampling the last two
   offsets of `x`. Enumerate the fourth and check that the fifth joins.
3. On a table hit, vary the third and fourth offsets of `y` to make an
   exact match. Commit `x` and carry `y` forward as the next known path.
   Backtrack when a split fails.

Finish each row with the five-cell join. The die occupies one limb, so
4,243 selectors remain. The class name occupies two, saving one selector.

### A seed in a class name

Python [allows `XID_Continue` characters after the first character of an identifier](https://docs.python.org/3/reference/lexical_analysis.html#names).
These selectors qualify and survive Python’s NFKC normalization. What
looks like `class fizzbuzz:` has 4,242 more characters before the colon.
Inside the top-level class body, `__qualname__` already holds that full
name. Encoding it gives the exact UTF-8 seed, without a string literal.

## Use the library

From the repository root, record the calls in the order you will make
them. Planning a shuffle leaves the input untouched.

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

`plan.state()` returns 624 words. Both it and `plan.seed()` accept
`reject_at=()` for planned retries. Only bounded draws of up to 32 bits
support retries. The greedy strategy can raise `ValueError` if it runs
out of consistent options. A different schedule may succeed.

`state_to_seed` and `selectors_for_state` accept 624 words, the internal
625-item tuple with index 624, or a fresh `Random.getstate()` result.
The separate Gaussian cache is ignored.

```python
from random import Random
from mt_smuggle import selectors_for_state

state = Random(123).getstate()
hat = "🎩" + selectors_for_state(state)
seed = int.from_bytes(hat.encode("u32")[8::4], "big")
assert Random(seed).getstate() == state
```

For direct UTF-8 seeding, prepend the same prefix you passed to the helper.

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

`plan.selectors(prefix)` chooses compact mode if every draw uses at most
three bits. Otherwise it uses one dense word per draw. Both assume
immediate acceptance and use a local deterministic search. If a bounded
search raises `RuntimeError`, try a different integer `nonce`.

* Use a nonempty prefix with a UTF-8 length divisible by four and a
  nonzero first 32-bit limb.
* Compact mode supports up to 227 draws of one to three bits. Draw count
  plus prefix limb count must be at most 391.
* Dense mode supports 220 words (880 bytes) with a four- or eight-byte
  prefix. Each additional four prefix bytes costs one word.

## Regenerate the examples

Use little-endian CPython 3.11+ and a UTF-8 terminal for the checked-in
files. [`generate.py`](generate.py) writes to `examples/` by default.

```sh
python3 generate.py
python3 generate.py --only fizzbuzz_6666 magic_show
python3 generate.py --portable --output build/portable
python3 -m pytest -q
ruff check
```

For CPython 3.9 and 3.10, `--portable` adds a UTF-8 declaration for older
tokenizers and supplies the byte order explicitly. The class uses
`big.__name__` to avoid a string literal. The UTF-32 examples still
require little-endian hardware.

After changing a featured example, copy its entire generated source into
the corresponding [README](README.md) fence. The tests compare the three
blocks with the files byte for byte and run each paste in an isolated
interpreter. They also regenerate both versions of the six scripts and
check the full output, including the spaces in the picture.
