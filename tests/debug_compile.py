"""Ad-hoc compiler debugging helper."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nightwatch.compiler import (  # noqa: E402
    CompilationError,
    _extract_outcome,
    _find_explicit_group,
    _GROUP_ALL,
    _GROUP_ANY,
    _parse_condition,
)

TEXTS = {
    "r-ato-02-v2": (
        "Decline it as an account takeover and freeze the account when three "
        "things come together: the customer's latest SIM swap was 60 minutes "
        "ago or less, it's a transfer to a payee this customer has never paid "
        "before, and either the amount is at least 50000 Taka or this account "
        "already made at least 1 outgoing payment (a transfer, MFS cash-out, "
        "card payment or bill payment) in the 10 minutes before this one. "
        "Once that matches, don't check any further rules."
    ),
    "r-ato-03": (
        "If the customer has failed to log in 2 or more times in the 45 minutes "
        "before this event, and their SIM was swapped 60 minutes ago or less, "
        "hold it for the analysts as an account takeover, and keep checking "
        "the rest"
    ),
    "r-ato-02-v1": (
        "If the customer's SIM was swapped 60 minutes ago or less, and it's a "
        "transfer to a payee they have never paid before, and on top of both "
        "of those either the amount is 50000 Taka or more or the account has "
        "already sent 1 or more outgoing payments (transfers, MFS cash-outs, "
        "card payments or bill payments) in the 10 minutes before this one, "
        "then decline it as an account takeover, freeze the account, and don't "
        "check any further rules."
    ),
}


def main() -> int:
    for name, text in TEXTS.items():
        print("=" * 70)
        print(name)
        then, cond, stop = _extract_outcome(text)
        print("  then  :", then)
        print("  stop  :", stop)
        print("  cond  :", cond[:200])
        try:
            parsed = _parse_condition(cond)
            print("  parsed:", json.dumps(parsed, indent=1))
        except CompilationError as exc:
            print("  ERROR :", exc)
            # Show group detection
            stripped = cond
            print("  ALL   :", _GROUP_ALL.search(stripped))
            print("  ANY   :", _GROUP_ANY.search(stripped))
            g = _find_explicit_group(stripped)
            if g:
                print("  kind  :", g[2])
                for i, leaf in enumerate(g[3]):
                    print(f"    leaf{i}: {leaf[:120]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
