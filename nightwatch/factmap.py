"""Collect the set of facts referenced by a compiled condition tree."""

from __future__ import annotations

from typing import Any, Dict, List

__all__ = ["collect_facts"]


def collect_facts(cond: Dict[str, Any]) -> List[str]:
    """Return every fact keyword referenced by ``cond``, in first-seen order."""
    out: List[str] = []
    seen = set()

    def walk(node: Dict[str, Any]) -> None:
        if not isinstance(node, dict):
            return
        if "all" in node:
            for child in node["all"]:
                walk(child)
            return
        if "any" in node:
            for child in node["any"]:
                walk(child)
            return
        if "not" in node:
            walk(node["not"])
            return
        fact = node.get("fact")
        if isinstance(fact, str) and fact not in seen:
            seen.add(fact)
            out.append(fact)

    walk(cond)
    return out
