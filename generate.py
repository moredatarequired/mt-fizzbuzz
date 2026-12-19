"""Regenerate the six standalone CPython random examples."""

from argparse import ArgumentParser
from itertools import product
from pathlib import Path
from random import Random

from mt_smuggle import (
    Solver,
    selectors_for_bytes,
    selectors_for_state,
)

EXAMPLES = Path(__file__).parent / "examples"
NAMES = (
    "fizzbuzz_class",
    "fizzbuzz_dice",
    "fizzbuzz_choice",
    "fizzbuzz_6666",
    "magic_show",
    "pie_to_pi",
)
FACE = (
    "  #########  ",
    " ########### ",
    "#############",
    "###  ###  ###",
    "###  ###  ###",
    "#############",
    "###  ###  ###",
    "###  ###  ###",
    "#############",
    "###  ###  ###",
    "###  ###  ###",
    "#############",
    " ########### ",
    "  #########  ",
)


def fizz(i):
    return int(i % 3 == 0) + 2 * int(i % 5 == 0)


DATA = "\n".join(
    str((i, "Fizz", "Buzz", "FizzBuzz")[fizz(i)]) for i in range(1, 101)
).encode()


def choice_loop(count):
    return f"""for i in range(1, {count + 1}):
    print(random.choice((i, "Fizz", "Buzz", "FizzBuzz")))
"""


def add_choices(plan, count):
    for i in range(1, count + 1):
        plan.choice(range(4), fizz(i))


def magic_show():
    deck = list(range(1, 53))
    shuffled = deck.copy()
    Random(514).shuffle(shuffled)
    plan = Solver().shuffle(deck, shuffled).shuffle(shuffled, deck)
    for row in FACE:
        for pixel in row:
            for _ in range(2):
                plan.choice(" #", pixel)
    for _ in range(6):
        plan.randint(1, 6, 6)
    add_choices(plan, 1000)
    body = """
deck = list(range(1, 53))
for _ in range(2):
    random.shuffle(deck)
    print(*deck)

for _ in range(14):
    print("".join(random.choice(" █") for _ in range(26)))
print(*(random.randint(1, 6) for _ in range(6)))

"""
    return selectors_for_state(plan.state()), body + choice_loop(1000)


def pie_seed():
    """Try supplementary selectors in order, shortest suffix first."""
    for length in range(3):
        for codes in product(range(0xE0100, 0xE01F0), repeat=length):
            seed = "🥧" + "".join(map(chr, codes))
            if Random(seed).randbytes(2) == "π".encode():
                return seed
    raise ValueError("no pie seed with at most two selectors")


def render(name, portable=False):
    if name == "pie_to_pi":
        return f'from random import Random\nprint(Random("{pie_seed()}").randbytes(2).decode())\n'

    print_bytes = f"print(random.randbytes({len(DATA)}).decode())"
    if name == "fizzbuzz_class":
        suffix = selectors_for_bytes("fizzbuzz", DATA)
        helper = "class big:\n    pass\n" if portable else ""
        order = ", big.__name__" if portable else ""
        return f"""import random
{helper}class fizzbuzz{suffix}:
    random.seed(int.from_bytes(__qualname__.encode(){order}))
    {print_bytes}
"""

    if name == "fizzbuzz_dice":
        emoji = "🎲"
        suffix = selectors_for_bytes(emoji, DATA)
        output = print_bytes + "\n"
    elif name == "fizzbuzz_choice":
        emoji = "🍺"
        plan = Solver()
        add_choices(plan, 100)
        suffix, output = plan.selectors(emoji), choice_loop(100)
    elif name == "fizzbuzz_6666":
        emoji = "🍺"
        plan = Solver()
        add_choices(plan, 6666)
        # Three extra skips near the first dependency and saturation
        # let the greedy solver find the other 182 rejections.
        state = plan.state(reject_at=(6213, 6237, 6825))
        suffix, output = selectors_for_state(state), choice_loop(6666)
    elif name == "magic_show":
        emoji = "🎩"
        suffix, output = magic_show()
    else:
        raise ValueError(f"unknown example: {name}")
    u32 = name in ("fizzbuzz_6666", "magic_show")
    encoding = '.encode("u32")[8::4]' if u32 else ".encode()"
    order = ', "big"' if portable else ""
    return f'import random\nrandom.seed(int.from_bytes("{emoji}{suffix}"{encoding}{order}))\n{output}'


def generate(output=EXAMPLES, *, portable=False, names=NAMES):
    output.mkdir(exist_ok=True, parents=True)
    # Older tokenizers can split a long UTF-8 line mid-character.
    header = "# coding: utf-8\n" if portable else ""
    for name in names:
        path = output / f"{name}.py"
        data = (header + render(name, portable)).encode()
        path.write_bytes(data)
        print(f"{path} ({len(data):,} bytes)", flush=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=EXAMPLES)
    parser.add_argument("--portable", action="store_true", help="target CPython 3.9+")
    parser.add_argument("--only", nargs="+", choices=NAMES, help="select examples")
    args = parser.parse_args()
    generate(args.output, portable=args.portable, names=args.only or NAMES)
