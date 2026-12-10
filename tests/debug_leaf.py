"""Trace the parse of a single condition fragment."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nightwatch.compiler import (  # noqa: E402
    CompilationError,
    _find_explicit_group,
    _parse_condition,
    _split_top_level,
    _strip_connectives,
    _AND,
    _OR,
)

FRAGMENT = (
    "either the amount is at least 50000 Taka or this account already made at "
    "least 1 outgoing payment (a transfer, MFS cash-out, card payment or bill "
    "payment) in the 10 minutes before this one"
)


def main() -> int:
    text = FRAGMENT
    print("fragment:", text)
    for name, sep, word in (("AND", _AND, "and"), ("OR", _OR, "or")):
        parts = _strip_connectives(_split_top_level(text, sep), word)
        print(f"{name} -> {len(parts)} parts")
        for p in parts:
            print("   ", repr(p))
            try:
                _parse_condition(p)
                print("      parsed OK")
            except CompilationError as exc:
                print("      ERROR:", exc)
    g = _find_explicit_group(text)
    print("group:", g[2] if g else None)
    for leaf in (g[3] if g else []):
        print("  leaf:", repr(leaf))
        try:
            _parse_condition(leaf)
            print("     parsed OK")
        except CompilationError as exc:
            print("     ERROR:", exc)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
