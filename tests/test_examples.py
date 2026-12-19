"""Check standalone sources and output independently of the generator."""

import ast
import re
import subprocess
import sys
import unicodedata
from pathlib import Path
from random import Random

import pytest

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"
CASES = {
    "fizzbuzz_class": ("fizzbuzz", 4242, 4),
    "fizzbuzz_dice": ("🎲", 4243, 3),
    "fizzbuzz_choice": ("🍺", 728, 4),
    "fizzbuzz_6666": ("🍺", 4984, 4),
    "magic_show": ("🎩", 4984, 14),
    "pie_to_pi": ("🥧", 2, 2),
}


def fizzbuzz(count):
    return "".join(
        ("Fizz" * (i % 3 == 0) + "Buzz" * (i % 5 == 0) or str(i)) + "\n"
        for i in range(1, count + 1)
    )


def expected(name):
    if name == "pie_to_pi":
        return "π\n"
    if name == "magic_show":
        deck = list(range(1, 53))
        shuffled = deck.copy()
        Random(514).shuffle(shuffled)
        lines = [" ".join(map(str, cards)) for cards in (shuffled, deck)]
        for y in range(14):
            margin = max(0, 2 - min(y, 13 - y)) * 2
            row = ("█" * (26 - 2 * margin)).center(26)
            if y in (3, 4, 6, 7, 9, 10):
                row = "    ".join(["█" * 6] * 3)
            lines.append(row)
        return "\n".join(lines) + "\n6 6 6 6 6 6\n" + fizzbuzz(1000)
    return fizzbuzz(6666 if name == "fizzbuzz_6666" else 100)


def check_output(path):
    result = subprocess.run(
        [sys.executable, "-I", str(path)], check=True, capture_output=True
    )
    assert result.stderr == b""
    assert result.stdout == expected(path.stem).encode()


@pytest.mark.parametrize("name", CASES)
def test_example(name):
    path = EXAMPLES / f"{name}.py"
    source = path.read_text(encoding="utf-8")
    prefix, count, lines = CASES[name]
    assert len(source.splitlines()) == lines
    assert "coding:" not in source and "big" not in source
    assert unicodedata.normalize("NFKC", source) == source
    start = source.index(prefix) + len(prefix)
    suffix = source[start : start + count]
    assert len(suffix) == count
    u32 = name in ("magic_show", "fizzbuzz_6666")
    for ch in suffix:
        assert 0xE0100 <= ord(ch) <= 0xE01EF or (u32 and 0xFE00 <= ord(ch) <= 0xFE0F)
        assert unicodedata.name(ch).startswith("VARIATION SELECTOR-")
    visible = source[:start] + source[start + count :]
    rest = visible.replace(prefix, "", 1)
    if name == "magic_show":
        assert 'random.choice(" █")' in rest
        rest = rest.replace("█", "", 1)
    assert rest.isascii()
    if name == "fizzbuzz_class":
        assert ast.parse(source).body[1].name == prefix + suffix
        assert "__qualname__.encode()" in visible
        assert '"' not in visible and "'" not in visible
    elif name == "pie_to_pi":
        assert (
            visible
            == 'from random import Random\nprint(Random("🥧").randbytes(2).decode())\n'
        )
    elif u32:
        assert f'random.seed(int.from_bytes("{prefix}".encode("u32")[8::4]))' in visible
    else:
        assert f'random.seed(int.from_bytes("{prefix}".encode()))' in visible
    if name in ("fizzbuzz_class", "fizzbuzz_dice"):
        assert "random.randbytes(412).decode()" in visible
        assert "Fizz" not in visible and "Buzz" not in visible
    elif name != "pie_to_pi":
        assert 'random.choice((i, "Fizz", "Buzz", "FizzBuzz"))' in visible
    check_output(path)


def test_readme_examples(tmp_path):
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    blocks = re.findall(r"^```python\n(.*?)^```$", readme, re.MULTILINE | re.DOTALL)
    names = ("pie_to_pi", "fizzbuzz_choice", "magic_show")
    assert len(blocks) == len(names)
    for name, block in zip(names, blocks):
        path = tmp_path / f"{name}.py"
        path.write_bytes(block.encode())
        assert path.read_bytes() == (EXAMPLES / path.name).read_bytes()
        check_output(path)


def test_rejection_schedule():
    source = (EXAMPLES / "fizzbuzz_6666.py").read_text(encoding="utf-8")
    beer = source.split('"')[1]
    rng = Random(int.from_bytes(beer.encode("u32")[8::4], "big"))
    rejected = set()
    accepted = []
    for i in range(6851):
        x = rng.getrandbits(3)
        if x >= 4:
            rejected.add(i)
        else:
            accepted.append((str(len(accepted) + 1), "Fizz", "Buzz", "FizzBuzz")[x])
    assert len(rejected) == 185
    assert {6213, 6237, 6825} <= rejected
    assert accepted == fizzbuzz(6666).splitlines()


@pytest.mark.parametrize("portable", [False, True])
def test_regenerate(tmp_path, portable):
    args = [sys.executable, str(ROOT / "generate.py"), "--output", str(tmp_path)]
    if portable:
        args.append("--portable")
    subprocess.run(args, check=True)
    assert {p.stem for p in tmp_path.iterdir()} == set(CASES)
    for path in tmp_path.iterdir():
        if portable:
            assert path.read_bytes().startswith(b"# coding: utf-8\n")
            check_output(path)
        else:
            assert path.read_bytes() == (EXAMPLES / path.name).read_bytes()


def test_select_examples(tmp_path):
    names = ["fizzbuzz_choice", "pie_to_pi"]
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "generate.py"),
            "--output",
            str(tmp_path),
            "--only",
            *names,
        ],
        check=True,
    )
    assert {p.stem for p in tmp_path.iterdir()} == set(names)
    for path in tmp_path.iterdir():
        assert path.read_bytes() == (EXAMPLES / path.name).read_bytes()
