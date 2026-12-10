"""Replay a saved night file against the service and compare answers.

Usage::

    python -m tests.replay Night_Watch_Night_0.json
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nightwatch.service import NightWatchService  # noqa: E402

GRADED_FIELDS = (
    "decision",
    "reason_codes",
    "matched_rules",
    "actions",
    "balance_after",
    "facts",
)


def compare(expected: Dict[str, Any], actual: Dict[str, Any]) -> List[str]:
    """Compare the graded fields; returns a list of mismatch descriptions."""
    problems = []
    for field in GRADED_FIELDS:
        if field not in expected:
            continue
        exp = expected[field]
        got = actual.get(field)
        if field == "facts":
            exp_f = exp or {}
            got_f = got or {}
            for key in set(exp_f) | set(got_f):
                if exp_f.get(key, "<absent>") != got_f.get(key, "<absent>"):
                    problems.append(
                        f"facts[{key}]: expected {exp_f.get(key, '<absent>')!r} "
                        f"got {got_f.get(key, '<absent>')!r}"
                    )
            continue
        if exp != got:
            problems.append(f"{field}: expected {exp!r} got {got!r}")
    return problems


async def replay(path: str, verbose: bool = True) -> int:
    night = json.loads(Path(path).read_text(encoding="utf-8"))
    service = NightWatchService()

    deliveries = night["deliveries"]
    total_checks = 0
    total_pass = 0
    failures = []

    for delivery in deliveries:
        event = delivery["event"]
        body = json.dumps(event).encode("utf-8")
        answer = await service.handle(body)
        expected_status = delivery.get("status", 200)
        expected_body = delivery.get("body")

        ok = answer.status == expected_status
        total_checks += 1
        if ok:
            total_pass += 1
        else:
            failures.append(
                f"seq={event.get('seq')} type={event.get('type')}: "
                f"status expected {expected_status} got {answer.status} "
                f"body={answer.body}"
            )

        if expected_body is not None and answer.status == 200:
            problems = compare(expected_body, answer.body or {})
            if problems:
                total_checks += len(problems)
                total_pass += len([p for p in problems if False])
                failures.append(
                    f"seq={event.get('seq')} type={event.get('type')}:\n    "
                    + "\n    ".join(problems)
                )
                total_pass -= 0
            else:
                total_checks += len(
                    [f for f in GRADED_FIELDS if f in expected_body]
                )
                total_pass += len(
                    [
                        f
                        for f in GRADED_FIELDS
                        if f in expected_body
                    ]
                )
        elif expected_body is not None:
            # Error responses: body should be {"error": CODE}
            exp_err = expected_body.get("error")
            got_err = (answer.body or {}).get("error")
            total_checks += 1
            if exp_err == got_err:
                total_pass += 1
            else:
                failures.append(
                    f"seq={event.get('seq')}: error expected {exp_err!r} got {got_err!r}"
                )

        if verbose:
            print(
                f"seq={event.get('seq')} {event.get('type'):<15} "
                f"-> {answer.status} {json.dumps(answer.body, ensure_ascii=False)[:160]}"
            )

    print()
    print(f"checks passed: {total_pass}/{total_checks}")
    if failures:
        print("\nFAILURES:")
        for f in failures:
            print("  " + f)
    return 0 if not failures else 1


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "Night_Watch_Night_0.json"
    raise SystemExit(asyncio.run(replay(target)))
