"""Probe which fact patterns match a given phrase."""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nightwatch.phrases import find_facts  # noqa: E402

PHRASES = [
    "the customer's latest SIM swap was 60 minutes ago or less",
    "their SIM was swapped 60 minutes ago or less",
    "the customer has failed to log in 2 or more times in the 45 minutes before this event",
    "the account has already sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments or bill payments) in the 10 minutes before this one",
    "the amount is 50000 Taka or more",
    "the amount is at least 50000 Taka",
    "it's a transfer to a payee they have never paid before",
    "it's a transfer to a payee this customer has never paid before",
]


def main() -> int:
    for p in PHRASES:
        matches, _ = find_facts(p)
        print(repr(p))
        for s, e, fact, _ in matches:
            print(f"    -> {fact}   [{p[s:e]!r}]")
        if not matches:
            print("    -> (no match)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
