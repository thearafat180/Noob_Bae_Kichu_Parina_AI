"""Compile a rule's English ``text`` into the structured condition form.

The compiler is deliberately forgiving about *wording* and strict about
*structure*: if it cannot pin down what the text says, it raises
``CompilationError`` so the caller can answer 422 COMPILATION_FAILED.

Pipeline
--------
1. ``_extract_outcome``  -> decision / reason / freeze / stop, and the
   condition text with the outcome clause removed.
2. ``_parse_condition``   -> boolean AST over leaf comparisons.
3. Leaf parsing matches fact phrases (from ``phrases.py``) and operators
   (from ``_OPERATORS``), then extracts the compared value.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple, Tuple

from .keywords import (
    AGE_BANDS,
    ALL_FACTS,
    BOOLEAN_FACTS,
    DECISIONS,
    FEATURES,
    FRAUD_REASONS,
    RAILS,
    SEGMENTS,
)
from .phrases import find_facts

__all__ = ["CompilationError", "compile_rule", "compile_ruleset"]


class CompilationError(Exception):
    """Raised when a rule text cannot be turned into a condition."""


# ---------------------------------------------------------------------------
# Outcome
# ---------------------------------------------------------------------------

_DECISION_PHRASES = [
    (r"\bdecline\s+it\b", "DECLINE"),
    (r"\bdecline\s+the\s+(?:payment|transaction|event)\b", "DECLINE"),
    (r"\bhold\s+it\s*(?:\(\s*for\s+the\s+analysts\s*\))?", "HOLD"),
    (r"\bhold\s+it\s+for\s+the\s+analysts", "HOLD"),
    (r"\bapprove\s+it\b", "APPROVE"),
    (r"\bapprove\s+the\s+(?:payment|transaction|event)\b", "APPROVE"),
]

_REASON_PHRASES = [
    (r"as\s+an?\s+account\s+takeover", "ACCOUNT_TAKEOVER"),
    (r"as\s+mule\s+activity", "MULE_ACTIVITY"),
    (r"as\s+a\s+social\s+engineering\s+scam", "SOCIAL_ENGINEERING_SCAM"),
    (r"as\s+card\s+testing", "CARD_TESTING"),
    (r"as\s+a?\s+dormant\s+reactivation", "DORMANT_REACTIVATION"),
    (r"with\s+no\s+fraud\s+reason", "NONE"),
]

_STOP_PHRASES = [
    (r"(?:and|,)?\s*(?:once\s+that\s+matches,?\s*)?don'?t\s+check\s+any\s+further\s+rules", True),
    (r"(?:and|,)?\s*(?:once\s+that\s+matches,?\s*)?do\s+not\s+check\s+any\s+further\s+rules", True),
    (r"(?:and|,)?\s*(?:once\s+that\s+matches,?\s*)?stop\s+checking\s+(?:the\s+rest\s+of\s+)?(?:the\s+)?rules", True),
    (r"(?:and|,)?\s*keep\s+checking\s+the\s+rest(?:\s+of\s+the\s+rules)?", False),
    (r"(?:and|,)?\s*continue\s+checking\s+the\s+rest", False),
]

# The desk usually writes "and freeze the account", but the spec's own worked
# example omits the connective ("... as an account takeover, freeze the
# account, ..."), so the leading "and" is optional.
_FREEZE_PHRASE = r"(?:and\s+|,\s*)?freeze\s+the\s+account"

_OUTCOME_LEAD = re.compile(
    r"\b(?:then|when\s+that\s+matches|once\s+that\s+matches|"
    r"if\s+that\s+matches|in\s+that\s+case|and\s+then)\b"
)


def _extract_outcome(text: str):
    """Split the outcome clause off the rule text.

    The outcome may come first or last.  Returns ``(then, condition_text, stop)``.

    The outcome *core* is the decision phrase, its reason and the freeze
    clause.  The stop clause is separate and may sit on either side of the
    condition.  The condition is whatever text remains outside the core.
    """
    lowered = text.lower()

    decision = None
    reason = None
    freeze = False
    stop = None

    # The outcome is always said completely.  Find the *last* occurrence of
    # each marker so that phrases like "approve it" inside a condition do not
    # win over the real outcome.
    for pat, dec in _DECISION_PHRASES:
        for m in re.finditer(pat, lowered):
            decision = (dec, m.start(), m.end())
            break
        if decision:
            break

    for pat, rsn in _REASON_PHRASES:
        m = None
        for cand in re.finditer(pat, lowered):
            m = cand
        if m:
            reason = (rsn, m.start(), m.end())
            break

    for pat, val in _STOP_PHRASES:
        m = None
        for cand in re.finditer(pat, lowered):
            m = cand
        if m:
            stop = (val, m.start(), m.end())
            break

    m_freeze = None
    for cand in re.finditer(_FREEZE_PHRASE, lowered):
        m_freeze = cand
    if m_freeze:
        freeze = True

    if decision is None:
        raise CompilationError("no decision phrase found")

    dec_name, dec_s, dec_e = decision

    # The outcome core is the union of the decision / reason / freeze spans.
    core = [(dec_s, dec_e)]
    if reason:
        core.append((reason[1], reason[2]))
    if m_freeze:
        core.append((m_freeze.start(), m_freeze.end()))
    core_s = min(s[0] for s in core)
    core_e = max(s[1] for s in core)

    # The condition is the text outside the core, minus the stop clause.
    head = text[:core_s]
    tail = text[core_e:]

    if stop:
        head = _strip_stop(head)
        tail = _strip_stop(tail)

    head = head.strip(" ,;:.")
    tail = tail.strip(" ,;:.")

    # Pick the side that actually carries a condition.
    if _has_condition_candidate(head) and _has_condition_candidate(tail):
        # Both sides look like conditions: the outcome leads the rule, so the
        # condition is the tail.
        cond_text = tail
    elif _has_condition_candidate(tail) and not _has_condition_candidate(head):
        cond_text = tail
    else:
        cond_text = head

    cond_text = _OUTCOME_LEAD.sub(" ", cond_text)
    cond_text = re.sub(r"\bonce\s+that\s+matches\b", " ", cond_text, flags=re.IGNORECASE)
    cond_text = re.sub(r"\s+", " ", cond_text).strip(" ,;.")

    rsn_name = reason[0] if reason else "NONE"

    then = {
        "decision": dec_name,
        "reason": rsn_name,
        "freeze": bool(freeze and dec_name == "DECLINE"),
    }
    return then, cond_text, (stop[0] if stop else False)


def _strip_stop(text: str) -> str:
    """Remove a stop clause from a fragment."""
    for pat, _val in _STOP_PHRASES:
        text = re.sub(pat, " ", text, flags=re.IGNORECASE)
    text = re.sub(r"\bonce\s+that\s+matches\b", " ", text, flags=re.IGNORECASE)
    return text


def _has_condition_candidate(text: str) -> bool:
    """Cheap check: does this fragment look like it holds a condition?"""
    from .phrases import find_facts

    if not text:
        return False
    matches, _ = find_facts(text)
    return bool(matches)


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

# op -> (regex for the operator phrase, kind)
#   kind "num"  -> numeric comparison, value must be an int
#   kind "eq"   -> equality against a literal (string / number / bool / null)
#   kind "set"  -> membership in a spoken list
_OPERATORS: List[Tuple[str, str, str]] = [
    # gte
    ("gte", r"(?:\b(\d+)\s+or\s+more\b|\b(?:at\s+least|no\s+less\s+than)\s+(\d+)\b|"
            r"\bgreater\s+than\s+or\s+equal\s+to\s+(\d+)\b)", "num"),
    # lte
    ("lte", r"(?:\b(\d+)\s+or\s+less\b|\b(?:no\s+more\s+than|at\s+most)\s+(\d+)\b|"
            r"\bless\s+than\s+or\s+equal\s+to\s+(\d+)\b)", "num"),
    # gt
    ("gt", r"(?:\bmore\s+than\s+(\d+)\b|\bgreater\s+than\s+(\d+)\b|"
           r"\babove\s+(\d+)\b|\bover\s+(\d+)\b)", "num"),
    # lt
    ("lt", r"(?:\bless\s+than\s+(\d+)\b|\bbelow\s+(\d+)\b|\bunder\s+(\d+)\b)", "num"),
    # eq / neq on numbers
    ("eq", r"\b(?:is\s+equal\s+to|equals|is)\s+the\s+number\s+(\d+)\b", "num_eq"),
    ("neq", r"\b(?:is\s+not\s+equal\s+to|is\s+something\s+other\s+than|is\s+not)\s+"
            r"the\s+number\s+(\d+)\b", "num_eq"),
    # contains_any
    ("contains_any", r"\bcontains\s+any\s+of\s+these,?\s+ignoring\s+case\s*:", "set_any"),
    # not_in / in
    ("not_in", r"\bis\s+none\s+of\b", "set_none"),
    ("in", r"\bis\s+one\s+of\b", "set_one"),
    # neq / eq on strings
    ("neq", r"\bis\s+not\s+equal\s+to\b", "str"),
    ("neq", r"\bis\s+something\s+other\s+than\b", "str"),
    ("neq", r"\bis\s+not\b", "str"),
    ("eq", r"\bis\s+equal\s+to\b", "str"),
    ("eq", r"\b(?:is|equals)\b", "str"),
    # is_missing
    ("is_missing", r"\bis\s+missing\s+or\s+null\b", "flag"),
]

# Order matters: gte/lte/gt/lt must be tried before generic "is".
_OP_RX = [
    # gte
    (op, re.compile(pat, re.IGNORECASE), kind)
    for op, pat, kind in [
        ("gte", r"(?:\b(\d+)\s*(?:Taka|taka|BDT)?\s+or\s+more\b|"
                r"\b(?:at\s+least|no\s+less\s+than)\s+(\d+)\b|"
                r"\bgreater\s+than\s+or\s+equal\s+to\s+(\d+)\b)", "num"),
        # lte
        ("lte", r"(?:\b(\d+)\s*(?:Taka|taka|BDT)?\s+or\s+less\b|"
                r"\b(?:no\s+more\s+than|at\s+most)\s+(\d+)\b|"
                r"\bless\s+than\s+or\s+equal\s+to\s+(\d+)\b)", "num"),
        # gt
        ("gt", r"(?:\bmore\s+than\s+(\d+)\b|\bgreater\s+than\s+(\d+)\b|"
               r"\babove\s+(\d+)\b|\bover\s+(\d+)\b)", "num"),
        # lt
        ("lt", r"(?:\bless\s+than\s+(\d+)\b|\bbelow\s+(\d+)\b|\bunder\s+(\d+)\b)", "num"),
        # eq / neq on numbers
        ("eq", r"\b(?:is\s+equal\s+to|equals|is)\s+the\s+number\s+(\d+)\b", "num_eq"),
        ("neq", r"\b(?:is\s+not\s+equal\s+to|is\s+something\s+other\s+than|is\s+not)\s+"
                r"the\s+number\s+(\d+)\b", "num_eq"),
        # contains_any
        ("contains_any", r"\bcontains\s+any\s+of\s+these,?\s+ignoring\s+case\s*:", "set_any"),
        # not_in / in
        ("not_in", r"\bis\s+none\s+of\b", "set_none"),
        ("in", r"\bis\s+one\s+of\b", "set_one"),
        # neq / eq on strings
        ("neq", r"\bis\s+not\s+equal\s+to\b", "str"),
        ("neq", r"\bis\s+something\s+other\s+than\b", "str"),
        ("neq", r"\bis\s+not\b", "str"),
        ("eq", r"\bis\s+equal\s+to\b", "str"),
        ("eq", r"\b(?:is|equals)\b", "str"),
        # is_missing
        ("is_missing", r"\bis\s+missing\s+or\s+null\b", "flag"),
        # Bare boundary words: the value is supplied by the fact phrase.
        ("gte", r"\bor\s+more\b", "num_bare"),
        ("lte", r"\bor\s+less\b", "num_bare"),
    ]
]


def _find_operator(text: str):
    """Find the best operator occurrence in ``text``.

    Returns ``(op, kind, match)`` or ``None``.
    """
    best = None
    for op, rx, kind in _OP_RX:
        m = rx.search(text)
        if not m:
            continue
        # A numeric operator that captured a number is stronger than a bare
        # "is"; among equals, the earliest wins and the longest match breaks
        # ties.
        has_number = kind in ("num", "num_eq") and any(
            g is not None for g in m.groups()
        )
        strength = 1 if has_number else 0
        key = (-strength, m.start(), -len(m.group(0)))
        if best is None or key < best[0]:
            best = (key, op, kind, m)
    if best is None:
        return None
    return best[1], best[2], best[3]


# ---------------------------------------------------------------------------
# Value extraction
# ---------------------------------------------------------------------------

_QUOTED = re.compile(r'"([^"]*)"')


def _extract_values(match: re.Match, kind: str, op: str, tail: str) -> List[Any]:
    """Extract compared value(s) from a leaf clause.

    ``match`` is the operator match (numeric operators carry their number in a
    capture group); ``tail`` is the text after the operator, which is where
    lists and quoted strings live.
    """
    if kind == "num" or kind == "num_eq":
        groups = [g for g in match.groups() if g is not None]
        if not groups:
            raise CompilationError("numeric operator without a number")
        return [int(groups[0])]
    if kind == "num_bare":
        # The value comes from the fact phrase itself.
        return []
    if kind == "flag":
        return [None]
    if kind in ("set_one", "set_none", "set_any"):
        return _extract_list(tail)
    # string comparison
    return _extract_string(tail)


def _extract_list(text: str) -> List[Any]:
    """Extract a spoken list of values after an 'is one of' style phrase."""
    # The list starts after the operator phrase and runs to the end of the
    # clause, separated by commas / "and".
    quoted = _QUOTED.findall(text)
    if quoted:
        return list(quoted)
    return _extract_bare_list(text)


def _extract_bare_list(text: str) -> List[Any]:
    """Extract an unquoted list of enum-ish values.

    Handles: ``is one of STUDENT, SALARIED``, ``is none of NPSB, RTGS``,
    ``is one of the string "7000"`` and empty-list phrasings.
    """
    if re.search(r"empty\s+list", text, re.IGNORECASE):
        return []
    # Cut the text at a natural clause boundary.
    cut = re.split(
        r"(?:,\s*(?:and\s+)?(?:and\s+)?|;\s*)\s*(?:and\s+)?"
        r"(?:if|when|or|but|so|because|which|that\s+is|then)\b",
        text,
        maxsplit=1,
    )
    body = cut[0]
    # Words that end the list.
    body = re.split(
        r"\b(?:if|when|which|because|so\s+that|and\s+then|then)\b", body, maxsplit=1
    )[0]
    parts = [p.strip() for p in re.split(r",|\band\b", body) if p.strip()]
    values: List[Any] = []
    for part in parts:
        part = part.strip(" .")
        if not part:
            continue
        values.append(_literal_from_words(part))
    return values


def _literal_from_words(text: str) -> Any:
    """Turn a spoken literal into a Python value."""
    text = text.strip()
    q = _QUOTED.search(text)
    if q:
        return q.group(1)
    m = re.fullmatch(r"the\s+number\s+(-?\d+)", text, re.IGNORECASE)
    if m:
        return int(m.group(1))
    m = re.fullmatch(r"(-?\d+)", text)
    if m:
        return int(m.group(1))
    if re.fullmatch(r"true", text, re.IGNORECASE):
        return True
    if re.fullmatch(r"false", text, re.IGNORECASE):
        return False
    if re.fullmatch(r"null", text, re.IGNORECASE):
        return None
    return text


def _extract_string(text: str) -> List[Any]:
    """Extract the single value for a string comparison."""
    q = _QUOTED.search(text)
    if q:
        return [q.group(1)]
    m = re.search(r"\bthe\s+string\s+\"?([^\"]+)\"?", text, re.IGNORECASE)
    if m:
        return [m.group(1).strip()]
    # Bare enum-ish word.
    words = _extract_bare_list(text)
    if not words:
        raise CompilationError("string comparison without a value")
    return [words[0]]


# ---------------------------------------------------------------------------
# Boolean structure
# ---------------------------------------------------------------------------

# Connectives, longest first.  The leading whitespace keeps them position
# anchored so ``_split_top_level`` can scan for them.
_AND = re.compile(r"\s+and\b", re.IGNORECASE)
_OR = re.compile(r"\s+or\b", re.IGNORECASE)
_NOT = re.compile(r"\bit\s+is\s+not\s+the\s+case\s+that\b", re.IGNORECASE)

# Phrases that connect clauses without adding meaning.
_NOISE = re.compile(
    r"\bon\s+top\s+of\s+(?:both\s+of\s+)?(?:those|that|these|this)\b|"
    r"\bin\s+addition\s+to\s+(?:those|that|these|this)\b|"
    r"\bin\s+addition\b|"
    r"\balong\s+with\s+(?:those|that|these|this)\b|"
    r"\bon\s+top\s+of\s+that\b|"
    r"\bin\s+addition\s+to\s+(?:the\s+)?(?:above|foregoing)\b|"
    r"\bas\s+well\s+as\s+(?:the\s+)?(?:above|those)\b|"
    r"\bin\s+contrast\s+to\s+(?:those|that|these|this)\b|"
    r"\bfor\s+(?:the\s+)?(?:above|foregoing)\s+reasons?\b",
    re.IGNORECASE,
)


class _Group:
    """A parsed boolean group: ``all`` / ``any`` / ``not``."""

    __slots__ = ("kind", "children")

    def __init__(self, kind: str, children: Optional[List[Any]] = None):
        self.kind = kind
        self.children = children or []


def _split_top_level(text: str, sep_re: re.Pattern) -> List[str]:
    """Split ``text`` on ``sep_re`` but not inside quotes or nested groups.

    ``or more`` / ``or less`` are boundary words, not separators, so they
    never split a clause.  A separator inside a matched fact phrase is also
    ignored — "the total amount of transfers and log-ins" is one fact.
    """
    parts = []
    depth = 0
    in_quote = False
    buf = []
    i = 0
    # Spans occupied by fact phrases; separators inside them are skipped.
    masked = _fact_spans(text)
    while i < len(text):
        ch = text[i]
        if in_quote:
            buf.append(ch)
            if ch == '"':
                in_quote = False
            i += 1
            continue
        if ch == '"':
            in_quote = True
            buf.append(ch)
            i += 1
            continue
        if ch in "([":
            depth += 1
            buf.append(ch)
            i += 1
            continue
        if ch in ")]":
            depth -= 1
            buf.append(ch)
            i += 1
            continue
        if depth == 0 and not _inside_span(masked, i):
            # Never split inside "N or more" / "N or less".
            boundary = re.match(r"\s+or\s+(?:more|less)\b", text[i:], re.IGNORECASE)
            if boundary:
                buf.append(boundary.group(0))
                i += boundary.end()
                continue
            m = sep_re.match(text, i)
            if m:
                parts.append("".join(buf))
                buf = []
                i = m.end()
                continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return parts


def _fact_spans(text: str) -> List[Tuple[int, int]]:
    """The spans of ``text`` occupied by matched fact phrases."""
    matches, _ = find_facts(text)
    return [(s, e) for s, e, _f, _g in matches]


def _inside_span(spans: List[Tuple[int, int]], index: int) -> bool:
    for s, e in spans:
        if s <= index < e:
            return True
    return False


def _strip_connectives(parts: List[str], sep_word: str) -> List[str]:
    out = []
    for p in parts:
        p = p.strip()
        p = re.sub(rf"^\s*{sep_word}\s+", "", p, flags=re.IGNORECASE)
        p = re.sub(rf"\s+{sep_word}\s*$", "", p, flags=re.IGNORECASE)
        if p:
            out.append(p)
    return out


# Group markers.
_GROUP_ALL = re.compile(
    r"\b(?:all\s+of\s+these\s*:|all\s+of\s+the\s+following\s*:|"
    r"all\s+of\s+these\s+conditions\s+are\s+met\s*:|"
    r"all\s+of\s+these\s+conditions\s*:|"
    r"all\s+of\s+the\s+following\s+conditions\s*:|"
    r"every\s+one\s+of\s+these\s*:|"
    r"each\s+of\s+these\s*:|"
    r"\b\w+\s+things?\s+(?:come\s+together|are\s+true|happen|must\s+hold)\s*:)",
    re.IGNORECASE,
)
_GROUP_ANY = re.compile(
    r"\b(?:any\s+one\s+of\s+these\s*:|any\s+of\s+these\s*:|"
    r"any\s+one\s+of\s+the\s+following\s*:|"
    r"any\s+of\s+the\s+following\s*:|"
    r"one\s+of\s+these\s*:|one\s+of\s+the\s+following\s*:)",
    re.IGNORECASE,
)
_GROUP_BOTH = re.compile(r"\bboth\b", re.IGNORECASE)
_GROUP_EITHER = re.compile(r"\beither\b", re.IGNORECASE)


def _split_spoken_list(body: str) -> Tuple[List[str], int]:
    """Split a spoken enumeration into its elements.

    Returns ``(leaves, consumed)`` where ``consumed`` is the character offset
    in ``body`` at which the enumeration ends.
    """
    leaves = _spoken_leaves(body)
    if not leaves:
        return [], 0
    last = leaves[-1].strip()
    idx = body.rfind(last)
    if idx < 0:
        idx = len(body)
    return leaves, idx + len(last)


def _spoken_leaves(body: str) -> List[str]:
    """The elements of a spoken enumeration."""
    body = body.strip()
    # Stop at a clause boundary that clearly ends the group.
    body = re.split(
        r"(?:,\s*)?\b(?:then|and\s+then|so|and\s+so|because|which\s+is|"
        r"when\s+that)\b",
        body,
        maxsplit=1,
        flags=re.IGNORECASE,
    )[0]
    leaves = _split_top_level(body, re.compile(r","))
    out = []
    for leaf in leaves:
        leaf = leaf.strip()
        leaf = re.sub(r"^\s*and\s+", "", leaf, flags=re.IGNORECASE)
        leaf = re.sub(r"^\s*or\s+", "", leaf, flags=re.IGNORECASE)
        if leaf:
            out.append(leaf)
    # A spoken list of "three things: A, B and C" — merge a trailing "and".
    if len(out) > 1 and re.search(r"\band\b", out[-1], re.IGNORECASE):
        last = out.pop()
        last = re.sub(r"^\s*and\s+", "", last, flags=re.IGNORECASE)
        if last:
            out.append(last)
    return out


def _find_explicit_group(text: str):
    """Locate an explicitly spoken group inside ``text``.

    Returns ``(start, end, kind, leaves)`` where ``[start, end)`` is the span
    of the whole group in ``text``, or ``None``.
    """
    # "all of these: A, B, C" / "any one of these: A, B, C"
    for marker, kind in ((_GROUP_ALL, "all"), (_GROUP_ANY, "any")):
        m = marker.search(text)
        if not m:
            continue
        body = text[m.end():]
        leaves, consumed = _split_spoken_list(body)
        if not leaves:
            continue
        return m.start(), m.end() + consumed, kind, leaves

    # "either A or B" / "both A and B"
    for marker, kind, sep in (
        (_GROUP_EITHER, "any", _OR),
        (_GROUP_BOTH, "all", _AND),
    ):
        m = marker.search(text)
        if not m:
            continue
        rest = text[m.end():]
        partner = r"\bor\b" if kind == "any" else r"\band\b"
        if not re.search(partner, rest, re.IGNORECASE):
            continue
        # The group is the marker plus its own leaves; the text before the
        # marker belongs to the outer condition.
        body = (" or " if kind == "any" else " and ") + rest
        leaves = _strip_connectives(_split_top_level(body, sep),
                                    "or" if kind == "any" else "and")
        if len(leaves) < 2:
            continue
        # The group ends where its last leaf ends in the original text.
        last = leaves[-1].strip()
        idx = text.rfind(last)
        if idx < 0:
            idx = m.end()
        return m.start(), idx + len(last), kind, leaves

    return None


def _find_not(text: str) -> Optional[str]:
    m = _NOT.search(text)
    if m:
        return text[: m.start()] + " " + text[m.end():]
    return None


def _empty_group(kind: str) -> Dict[str, Any]:
    return {"all": []} if kind == "all" else {"any": []}


# ---------------------------------------------------------------------------
# Leaf parsing
# ---------------------------------------------------------------------------

_WINDOW_MIN = re.compile(r"\b(\d+)\s*minutes?\b", re.IGNORECASE)
_WINDOW_MIN2 = re.compile(r"\b(\d+)\s*m\b", re.IGNORECASE)


def _resolve_windowed_feature(fact: str, text: str, groups) -> Optional[str]:
    """Resolve a windowed feature placeholder using the numbers in ``text``."""
    nums = [int(g) for g in (groups or ()) if g and g.isdigit()]
    windows = nums + [int(m.group(1)) for m in _WINDOW_MIN.finditer(text)]
    windows += [int(m.group(1)) for m in _WINDOW_MIN2.finditer(text)]
    if not windows:
        return None

    if fact == "__FAILED_LOGINS__":
        return _failed_logins_name(windows[0])
    if fact == "__FAILED_LOGINS_CV__":
        # The first capture is the count, the second is the window.
        return _failed_logins_name(windows[1]) if len(windows) > 1 else None
    if fact == "__FAILED_LOGINS_NV__":
        return _failed_logins_name(windows[0])

    w = windows[-1]
    if fact == "__CARD_COUNT__":
        for cand in (5, 10, 15, 30):
            if cand == w:
                if w == 5:
                    return "f.card_cnt_5m"
                if w == 10:
                    return "f.card_count_10m"
                if w == 15:
                    return "f.card_txn_15m"
                return "f.card_30m"
        return None
    if fact == "__CARD_MAX__":
        for cand in (30, 120):
            if cand == w:
                return f"f.card_max_{w}m"
        return None
    if fact == "__CASH_COUNT__":
        for cand in (10, 60):
            if cand == w:
                return f"f.cashouts_{w}m" if w != 60 else "f.cash_count_60m"
        return None
    if fact == "__CASH_COUNT_CUSTOMER__":
        return "f.cash_count_60m" if w == 60 else None
    if fact == "__TR_MAX__":
        return "f.tr_max_60m" if w == 60 else None
    if fact == "__CASH_MAX__":
        return "f.cash_max_45m" if w == 45 else None
    if fact == "__CP_SENDERS__":
        for cand in (15, 30, 60):
            if cand == w:
                if w == 15:
                    return "f.senders_15m"
                if w == 30:
                    return "f.cp_senders_30m"
                return "f.senders_to_cp_60m"
        return None
    if fact == "__SMALL_CARD__":
        return "f.small_card_10m" if w == 10 else None
    if fact == "__OUT_COUNT__":
        if w == 60:
            return "f.out_cnt_60m"
        if w in (10, 15, 20, 25, 30):
            return f"f.out_count_{w}m"
        return None
    if fact == "__OUT_SUM__":
        if w == 30:
            return "f.out_sum_30m"
        if w in (15, 60, 90):
            return f"f.out_sum_{w}m"
        return None
    if fact == "__OUT_SUM_INC__":
        if w == 30:
            return "f.out_sum_30m_inc"
        if w in (15, 60, 90):
            return f"f.out_sum_{w}m"
        return None
    if fact == "__OUT_NEW_SUM__":
        return "f.out_new_sum_90m" if w == 90 else None
    return None


def _failed_logins_name(window: int) -> Optional[str]:
    """Map a failed-login window onto its feature keyword."""
    if window == 25:
        return "f.failed_25m"
    if window in (20, 30, 45, 60):
        return f"f.failed_logins_{window}m"
    return None


# "X was N minutes ago" -> the fact it names.
_AGO_FACT = [
    (r"sim\s+(?:swap|was\s+swapped)", "f.mins_since_sim_swap"),
    (r"device\s+(?:change|was\s+changed)", "f.mins_since_device_change"),
    (r"password\s+(?:reset|was\s+reset)", "f.mins_since_reset"),
    (r"login\s+failed|failed\s+login", "f.mins_since_fail"),
    (r"successful\s+login|logged\s+in\s+successfully", "f.mins_since_login"),
    (
        r"outgoing\s+payment\s+(?:was\s+)?made|money\s+was\s+sent\s+out|"
        r"an\s+outgoing\s+payment\s+was\s+made",
        "f.mins_since_out",
    ),
]


def _resolve_ago_feature(text: str):
    """Resolve the ``__MINS_SINCE_AGO__`` placeholder.

    Returns ``(fact, minutes)`` where ``minutes`` is the elapsed time said
    inside the phrase itself.
    """
    m = re.search(r"(\d+)\s*minutes?\s+ago", text, re.IGNORECASE)
    if not m:
        return None
    minutes = int(m.group(1))
    for pat, fact in _AGO_FACT:
        if re.search(pat, text, re.IGNORECASE):
            return fact, minutes
    return None


def _parse_leaf(text: str) -> Dict[str, Any]:
    """Parse a single comparison into ``{"fact","op","value"}``."""
    text = text.strip()
    if not text:
        raise CompilationError("empty condition")

    # Drop leading connectives and trailing punctuation that belong to the
    # clause structure rather than to the comparison.
    text = re.sub(r"^\s*(?:if|when|that|the\s+case\s+where)\b[\s,:]*", "", text,
                  flags=re.IGNORECASE)
    text = text.strip(" ,;:.")

    matches, leftover = find_facts(text)
    if not matches:
        raise CompilationError(f"no fact found in {text!r}")

    # Pick the longest fact match as the anchor.
    matches = sorted(matches, key=lambda t: (-(t[1] - t[0]), t[0]))
    anchor = matches[0]
    fact = anchor[2]
    groups = anchor[3] or ()

    # "X was N minutes ago" carries both the fact and the compared value.
    if fact == "__MINS_SINCE_AGO__":
        resolved = _resolve_ago_feature(text)
        if resolved is None:
            raise CompilationError("cannot resolve the minutes-ago phrase")
        fact, minutes = resolved
        after = text[anchor[1]:]
        if re.search(r"\bor\s+less\b|\bno\s+more\s+than\b|\bat\s+most\b",
                     after, re.IGNORECASE):
            return {"fact": fact, "op": "lte", "value": minutes}
        if re.search(r"\bor\s+more\b|\bat\s+least\b|\bno\s+less\s+than\b",
                     after, re.IGNORECASE):
            return {"fact": fact, "op": "gte", "value": minutes}
        if re.search(r"\bless\s+than\b", after, re.IGNORECASE):
            return {"fact": fact, "op": "lt", "value": minutes}
        if re.search(r"\bmore\s+than\b", after, re.IGNORECASE):
            return {"fact": fact, "op": "gt", "value": minutes}
        return {"fact": fact, "op": "eq", "value": minutes}

    if fact == "__FAILED_LOGINS_CV__":
        # "failed to log in 2 or more times in the 45 minutes before ...":
        # group 1 is the count, group 2 is the window.
        count = int(groups[0]) if groups and groups[0] else None
        window = int(groups[1]) if len(groups) > 1 and groups[1] else None
        if count is None or window is None:
            raise CompilationError("cannot resolve the failed-login phrase")
        name = _failed_logins_name(window)
        if name is None:
            raise CompilationError("unknown failed-login window")
        return {"fact": name, "op": "gte", "value": count}

    if fact.startswith("__"):
        resolved = _resolve_windowed_feature(fact, text, groups)
        if resolved is None:
            raise CompilationError(f"cannot resolve feature {fact}")
        fact = resolved

    # Strip the fact phrase out of the text so the operator/value can be found.
    before = text[: anchor[0]]
    after = text[anchor[1]:]
    rest = before + " " + after

    found = _find_operator(rest)
    if found is None:
        # A boolean fact stated on its own ("a payee they have never paid
        # before") means "the fact is true".
        if fact in BOOLEAN_FACTS:
            return {"fact": fact, "op": "eq", "value": True}
        raise CompilationError(f"no operator in {text!r}")
    op, kind, m = found

    tail = rest[m.end():]
    values = _extract_values(m, kind, op, tail)

    if op in ("in", "not_in", "contains_any"):
        value = values
        if op == "contains_any":
            value = [str(v) for v in values]
    elif op == "is_missing":
        value = None
    elif kind == "num_bare":
        # The number was carried by the fact phrase itself; the operator
        # words ("or less" / "or more") supplied the boundary.
        raise CompilationError(f"bare numeric operator without a value in {text!r}")
    elif not values:
        if fact in BOOLEAN_FACTS:
            return {"fact": fact, "op": op, "value": True}
        raise CompilationError(f"operator without a value in {text!r}")
    else:
        value = values[0]

    return {"fact": fact, "op": op, "value": value}


def _looks_like_condition(text: str) -> bool:
    """True when ``text`` contains a fact and an operator.

    Some facts determine the whole comparison by themselves: a boolean fact
    stated on its own ("a payee they have never paid before") and a phrase
    that carries both the fact and the value ("failed to log in 2 or more
    times in the 45 minutes before this event").
    """
    matches, _ = find_facts(text)
    if not matches:
        return False
    rest = text
    for s, e, fact, _g in sorted(matches, key=lambda t: -(t[1] - t[0])):
        rest = rest[:s] + " " + rest[e:]
    if _find_operator(rest) is not None:
        return True
    # Facts that stand alone as a complete comparison.
    for _s, _e, fact, _g in matches:
        if fact in BOOLEAN_FACTS or fact.startswith("__"):
            return True
    return False


def _parse_condition(text: str) -> Dict[str, Any]:
    """Parse a condition into the structured form."""
    text = text.strip()
    if not text:
        raise CompilationError("empty condition")

    # Clause-connecting phrases that carry no meaning of their own.
    text = _NOISE.sub(" ", text)
    text = re.sub(r"\s+", " ", text).strip(" ,;.")

    # "it is not the case that ..." -> wrap in not
    not_text = _find_not(text)
    if not_text is not None:
        inner = _parse_condition(not_text)
        return {"not": inner}

    # Empty-group statements.
    if re.search(r"all\s+of\s+an\s+empty\s+list\s+of\s+conditions", text, re.IGNORECASE):
        return _empty_group("all")
    if re.search(r"(?:one\s+of\s+an\s+empty\s+list|any\s+one\s+of\s+an\s+empty\s+list)",
                 text, re.IGNORECASE):
        return _empty_group("any")

    # An explicitly spoken group binds tighter than a flat conjunction, so
    # find it first and treat it as a single element of the outer structure.
    found = _find_explicit_group(text)
    if found is not None:
        g_start, g_end, kind, leaves = found
        group = {kind: [_parse_condition(leaf) for leaf in leaves]}
        head = text[:g_start].strip(" ,;:.")
        tail = text[g_end:].strip(" ,;:.")
        # A leading connective belongs to the sentence, not to the condition.
        head = re.sub(r"^\s*(?:when|if|where|that)\b\s*", "", head, flags=re.IGNORECASE)
        head = head.strip(" ,;:.")
        if not head and not tail:
            return group
        # The connective that links the group to the rest of the text.
        connective = "and"
        if re.search(r"\bor\b\s*$", head, re.IGNORECASE):
            connective = "or"
        elif re.search(r"^\s*or\b", tail, re.IGNORECASE):
            connective = "or"
        if head:
            head = re.sub(r"\s+(?:and|or)\s*$", "", head, flags=re.IGNORECASE)
        if tail:
            tail = re.sub(r"^\s*(?:and|or)\s+", "", tail, flags=re.IGNORECASE)
            tail = tail.strip(" ,;:.")
        if not head and not tail:
            return group

        # The head may itself be a list of clauses; they all join the group
        # with the same connective.
        elements: List[Any] = []
        if head:
            head_parts = _strip_connectives(_split_top_level(head, _AND), "and")
            if len(head_parts) > 1:
                elements.extend(_parse_condition(p) for p in head_parts)
            else:
                elements.append(_parse_condition(head))
        elements.append(group)
        if tail:
            elements.append(_parse_condition(tail))
        return {"all" if connective == "and" else "any": elements}

    # "A and B"
    parts = _strip_connectives(_split_top_level(text, _AND), "and")
    if len(parts) > 1:
        return {"all": [_parse_condition(p) for p in parts]}

    # "A or B"
    parts = _strip_connectives(_split_top_level(text, _OR), "or")
    if len(parts) > 1:
        return {"any": [_parse_condition(p) for p in parts]}

    # Leaf?
    if _looks_like_condition(text):
        return _parse_leaf(text)

    raise CompilationError(f"cannot parse condition {text!r}")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def compile_rule(rule: Dict[str, Any]) -> Dict[str, Any]:
    """Compile one rule dict into ``{"id","when","then","stop"}``."""
    try:
        then, cond_text, stop = _extract_outcome(rule["text"])
    except CompilationError:
        raise
    except Exception as exc:  # pragma: no cover - defensive
        raise CompilationError(str(exc)) from exc

    when = _parse_condition(cond_text)

    return {
        "id": rule["id"],
        "when": when,
        "then": then,
        "stop": bool(stop),
    }


def compile_ruleset(ruleset: Dict[str, Any]) -> Dict[str, Any]:
    """Compile a whole ruleset.

    Returns ``{"version","default","rules":[compiled...]}``.
    """
    version = ruleset.get("version")
    default = ruleset.get("default") or {"decision": "APPROVE", "reason": "NONE"}

    compiled = []
    for rule in ruleset.get("rules") or []:
        if not rule.get("enabled", True):
            continue
        entry = compile_rule(rule)
        entry["_priority"] = rule.get("priority", 0)
        compiled.append(entry)

    # Evaluation order: priority ascending, then id ascending (code point).
    compiled.sort(key=lambda r: (r["_priority"], r["id"]))

    return {"version": version, "default": default, "rules": compiled}
