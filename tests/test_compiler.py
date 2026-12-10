"""Compiler-level regression tests for the English rule language."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nightwatch.compiler import (  # noqa: E402
    CompilationError,
    compile_ruleset,
)


ATO_02_TEXT = (
    "If the customer's SIM was swapped 60 minutes ago or less, and it's a "
    "transfer to a payee they have never paid before, and on top of both of "
    "those either the amount is 50000 Taka or more or the account has already "
    "sent 1 or more outgoing payments (transfers, MFS cash-outs, card payments "
    "or bill payments) in the 10 minutes before this one, then decline it as "
    "an account takeover, freeze the account, and don't check any further rules."
)

ATO_03_TEXT = (
    "If the customer failed to log in 2 or more times in the 45 minutes before "
    "this event, and their SIM was swapped 60 minutes ago or less, hold it for "
    "the analysts as an account takeover, and keep checking the rest"
)

ATO_02_EXPECTED_WHEN = {
    "all": [
        {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
        {"fact": "counterparty.is_new", "op": "eq", "value": True},
        {
            "any": [
                {"fact": "event.amount", "op": "gte", "value": 50000},
                {"fact": "f.out_count_10m", "op": "gte", "value": 1},
            ]
        },
    ]
}


def _compile(rule_id: str, text: str, priority: int = 10):
    ruleset = {
        "version": "v",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {"id": rule_id, "priority": priority, "enabled": True, "text": text}
        ],
    }
    compiled = compile_ruleset(ruleset)["rules"]
    assert len(compiled) == 1
    return compiled[0]


def test_r_ato_02_v2_compiles_to_spec_shape():
    rule = _compile("r-ato-02-v2", ATO_02_TEXT)
    assert rule["when"] == ATO_02_EXPECTED_WHEN
    assert rule["then"] == {
        "decision": "DECLINE",
        "reason": "ACCOUNT_TAKEOVER",
        "freeze": True,
    }
    assert rule["stop"] is True


def test_r_ato_03_compiles_to_spec_shape():
    rule = _compile("r-ato-03", ATO_03_TEXT)
    assert rule["when"] == {
        "all": [
            {"fact": "f.failed_logins_45m", "op": "gte", "value": 2},
            {"fact": "f.mins_since_sim_swap", "op": "lte", "value": 60},
        ]
    }
    assert rule["then"] == {
        "decision": "HOLD",
        "reason": "ACCOUNT_TAKEOVER",
        "freeze": False,
    }
    assert rule["stop"] is False


def test_r_ato_02_v1_compiles_to_spec_shape():
    rule = _compile("r-ato-02-v1", ATO_02_TEXT)
    assert rule["when"] == ATO_02_EXPECTED_WHEN
    assert rule["then"]["decision"] == "DECLINE"
    assert rule["then"]["freeze"] is True
    assert rule["stop"] is True


@pytest.mark.parametrize(
    "text, expected_freeze",
    [
        (
            "If the customer's SIM was swapped 60 minutes ago or less, then "
            "decline it as an account takeover, and freeze the account, and "
            "don't check any further rules.",
            True,
        ),
        (
            "If the customer's SIM was swapped 60 minutes ago or less, then "
            "decline it as an account takeover, freeze the account, and don't "
            "check any further rules.",
            True,
        ),
        (
            "If the customer's SIM was swapped 60 minutes ago or less, then "
            "decline it as an account takeover, and don't check any further "
            "rules.",
            False,
        ),
    ],
)
def test_freeze_phrase_tolerates_missing_connective(text, expected_freeze):
    rule = _compile("R-1", text)
    assert rule["then"]["freeze"] is expected_freeze


def test_freeze_is_ignored_for_non_decline_rules():
    rule = _compile(
        "R-1",
        "If the customer's SIM was swapped 60 minutes ago or less, then hold "
        "it for the analysts as mule activity and freeze the account.",
    )
    assert rule["then"]["decision"] == "HOLD"
    assert rule["then"]["freeze"] is False


def test_disabled_rules_are_skipped_entirely():
    ruleset = {
        "version": "v",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {
                "id": "R-OFF",
                "priority": 1,
                "enabled": False,
                "text": "this text is not a valid rule at all",
            },
            {"id": "R-ON", "priority": 2, "enabled": True, "text": ATO_03_TEXT},
        ],
    }
    compiled = compile_ruleset(ruleset)["rules"]
    assert [r["id"] for r in compiled] == ["R-ON"]


def test_rules_are_ordered_by_priority_then_id():
    ruleset = {
        "version": "v",
        "default": {"decision": "APPROVE", "reason": "NONE"},
        "rules": [
            {"id": "R-B", "priority": 5, "enabled": True, "text": ATO_03_TEXT},
            {"id": "R-A", "priority": 5, "enabled": True, "text": ATO_03_TEXT},
            {"id": "R-C", "priority": 1, "enabled": True, "text": ATO_03_TEXT},
        ],
    }
    compiled = compile_ruleset(ruleset)["rules"]
    assert [r["id"] for r in compiled] == ["R-C", "R-A", "R-B"]


def test_uncompilable_text_raises():
    with pytest.raises(CompilationError):
        _compile("R-BAD", "the customer has a high risk score, then decline it")
