"""Decision pipeline, ledger mechanics and response shape."""

from __future__ import annotations

import pytest

from tests.helpers import (
    Client,
    analyst_verdict,
    beneficiary_add,
    card_txn,
    config,
    customer,
    device_change,
    envelope,
    login,
    minutes,
    remittance,
    rule,
    rules_update,
    ruleset,
    salary,
    session_start,
    sim_swap,
    transfer,
)

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [],
       "actions": []}


# ---------------------------------------------------------------------------
# Non-money events
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_session_start_acks():
    client = Client()
    answer = await client.start()
    assert answer["status"] == 200
    assert answer["body"] == ACK


@pytest.mark.asyncio
async def test_all_non_money_events_ack():
    client = Client()
    await client.start()
    events = [
        login(2),
        sim_swap(3),
        device_change(4),
        envelope("S-1", 5, "PASSWORD_RESET", customer=customer(),
                 device_id="D-1", method="SMS_OTP"),
        beneficiary_add(6),
        envelope("S-1", 7, "SESSION_END"),
    ]
    for answer in await client.seqs(events):
        assert answer["status"] == 200
        assert answer["body"] == ACK


# ---------------------------------------------------------------------------
# Money in
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_money_in_credits_and_approves():
    client = Client()
    await client.start()
    answer = await client.send(salary(2, 25000))
    body = answer["body"]
    assert body["decision"] == "APPROVE"
    assert body["reason_codes"] == ["NONE"]
    assert body["matched_rules"] == []
    assert body["balance_after"] == 125000


@pytest.mark.asyncio
async def test_money_in_ignores_rules():
    client = Client()
    await client.start(cfg=config(rules=ruleset(
        rule("R-1", "The amount is 1 Taka or more, then decline it as card testing.")
    )))
    answer = await client.send(salary(2, 25000))
    assert answer["body"]["decision"] == "APPROVE"
    assert answer["body"]["matched_rules"] == []


@pytest.mark.asyncio
async def test_money_in_to_frozen_account_still_credited():
    client = Client()
    rules = ruleset(rule(
        "R-FRZ",
        "The amount is 100000 Taka or more, then decline it as mule activity "
        "and freeze the account.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(salary(2, 200000))
    frozen = await client.send(transfer(3, 100000))
    assert frozen["body"]["decision"] == "DECLINE"
    assert frozen["body"]["actions"] == [{"type": "FREEZE", "account_id": "A-1"}]
    credited = await client.send(remittance(4, 5000))
    assert credited["body"]["decision"] == "APPROVE"
    # 100000 opening + 200000 salary + 5000 remittance; the declined
    # transfer did not debit.
    assert credited["body"]["balance_after"] == 305000


# ---------------------------------------------------------------------------
# Money out
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_approve_debits_balance():
    client = Client()
    await client.start()
    answer = await client.send(transfer(2, 30000))
    assert answer["body"]["decision"] == "APPROVE"
    assert answer["body"]["balance_after"] == 70000


@pytest.mark.asyncio
async def test_insufficient_funds():
    client = Client()
    await client.start()
    answer = await client.send(transfer(2, 150000))
    body = answer["body"]
    assert body["decision"] == "DECLINE"
    assert body["reason_codes"] == ["INSUFFICIENT_FUNDS"]
    assert body["matched_rules"] == []
    assert body["actions"] == []
    assert body["balance_after"] == 100000


@pytest.mark.asyncio
async def test_frozen_account_declines_money_out():
    client = Client()
    rules = ruleset(rule(
        "R-FRZ",
        "The amount is 100000 Taka or more, then decline it as mule activity "
        "and freeze the account.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 100000))
    later = await client.send(transfer(3, 1000))
    assert later["body"]["decision"] == "DECLINE"
    assert later["body"]["reason_codes"] == ["ACCOUNT_FROZEN"]
    assert later["body"]["matched_rules"] == []
    assert later["body"]["actions"] == []


@pytest.mark.asyncio
async def test_freeze_only_applies_to_decline_rules():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD",
        "The amount is 1000 Taka or more, then hold it for the analysts as "
        "mule activity and freeze the account.",
    ))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 5000))
    assert answer["body"]["decision"] == "HOLD"
    assert answer["body"]["actions"] == []


# ---------------------------------------------------------------------------
# Internal transfers
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_internal_transfer_credits_receiver():
    client = Client()
    await client.start()
    answer = await client.send(transfer(2, 20000, rail="INTERNAL",
                                        cp_account="A-2"))
    assert answer["body"]["decision"] == "APPROVE"
    assert answer["body"]["balance_after"] == 80000
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-2") == 70000


@pytest.mark.asyncio
async def test_internal_transfer_hold_does_not_credit_receiver():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD", "The amount is 1000 Taka or more, then hold it for the "
                  "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 20000, rail="INTERNAL", cp_account="A-2"))
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-2") == 50000


@pytest.mark.asyncio
async def test_internal_transfer_legit_verdict_credits_receiver():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD", "The amount is 1000 Taka or more, then hold it for the "
                  "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 20000, rail="INTERNAL", cp_account="A-2"))
    await client.send(analyst_verdict(3, 2, "LEGIT"))
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-2") == 70000
    assert sess.available_balance("A-1") == 80000


# ---------------------------------------------------------------------------
# Holds and analyst verdicts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hold_reserves_balance():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD", "The amount is 1000 Taka or more, then hold it for the "
                  "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 30000))
    assert answer["body"]["decision"] == "HOLD"
    assert answer["body"]["balance_after"] == 70000


@pytest.mark.asyncio
async def test_fraud_verdict_releases_reserved_amount():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD", "The amount is 1000 Taka or more, then hold it for the "
                  "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 30000))
    verdict = await client.send(analyst_verdict(3, 2, "FRAUD"))
    assert verdict["status"] == 200
    assert verdict["body"] == ACK
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-1") == 100000


@pytest.mark.asyncio
async def test_legit_verdict_captures_reserved_amount():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD", "The amount is 1000 Taka or more, then hold it for the "
                  "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 30000))
    await client.send(analyst_verdict(3, 2, "LEGIT"))
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-1") == 70000


@pytest.mark.asyncio
async def test_verdict_on_non_hold_has_no_money_effect():
    client = Client()
    await client.start()
    await client.send(transfer(2, 30000))
    await client.send(analyst_verdict(3, 2, "FRAUD"))
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-1") == 70000


@pytest.mark.asyncio
async def test_fraud_verdict_marks_payee_as_fraudster():
    client = Client()
    await client.start()
    await client.send(transfer(2, 1000, cp_account="X-99"))
    await client.send(analyst_verdict(3, 2, "FRAUD"))
    sess = client.service.store.get("S-1")
    assert sess.fraud_payees.get("X-99") is True


# ---------------------------------------------------------------------------
# Hold capacity
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_hold_capacity_exceeded_turns_hold_into_approve():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD", "The amount is 1000 Taka or more, then hold it for the "
                  "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules, hold_capacity_per_hour=1))
    first = await client.send(transfer(2, 1000))
    assert first["body"]["decision"] == "HOLD"
    second = await client.send(transfer(3, 1000))
    assert second["body"]["decision"] == "APPROVE"
    assert second["body"]["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]
    assert second["body"]["matched_rules"] == ["R-HOLD"]


@pytest.mark.asyncio
async def test_hold_capacity_does_not_come_back_after_resolution():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD", "The amount is 1000 Taka or more, then hold it for the "
                  "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules, hold_capacity_per_hour=1))
    await client.send(transfer(2, 1000))
    await client.send(analyst_verdict(3, 2, "FRAUD"))
    second = await client.send(transfer(4, 1000))
    assert second["body"]["decision"] == "APPROVE"
    assert second["body"]["reason_codes"] == ["HOLD_CAPACITY_EXCEEDED"]


@pytest.mark.asyncio
async def test_hold_capacity_is_per_hour():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD", "The amount is 1000 Taka or more, then hold it for the "
                  "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules, hold_capacity_per_hour=1))
    first = await client.send(transfer(2, 1000, ts=minutes(5)))
    assert first["body"]["decision"] == "HOLD"
    same_hour = await client.send(transfer(3, 1000, ts=minutes(10)))
    assert same_hour["body"]["decision"] == "APPROVE"
    next_hour = await client.send(transfer(4, 1000, ts=minutes(70)))
    assert next_hour["body"]["decision"] == "HOLD"


# ---------------------------------------------------------------------------
# Rule matching combinations
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_most_severe_decision_wins():
    client = Client()
    rules = ruleset(
        rule("R-HOLD", "The amount is 1000 Taka or more, then hold it for "
                       "the analysts as mule activity.", priority=10),
        rule("R-DEC", "The amount is 2000 Taka or more, then decline it as "
                      "card testing.", priority=20),
    )
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 5000))
    body = answer["body"]
    assert body["decision"] == "DECLINE"
    assert body["matched_rules"] == ["R-HOLD", "R-DEC"]
    assert body["reason_codes"] == ["MULE_ACTIVITY", "CARD_TESTING"]


@pytest.mark.asyncio
async def test_stop_rule_halts_evaluation():
    client = Client()
    rules = ruleset(
        rule("R-DEC", "The amount is 1000 Taka or more, then decline it as "
                      "card testing and don't check any further rules.",
             priority=10),
        rule("R-LATER", "The amount is 1 Taka or more, then hold it for the "
                        "analysts as mule activity.", priority=20),
    )
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 5000))
    assert answer["body"]["matched_rules"] == ["R-DEC"]
    assert answer["body"]["decision"] == "DECLINE"


@pytest.mark.asyncio
async def test_non_matching_stop_rule_has_no_effect():
    client = Client()
    rules = ruleset(
        rule("R-SKIP", "The amount is 900000 Taka or more, then decline it as "
                       "card testing and don't check any further rules.",
             priority=10),
        rule("R-LATER", "The amount is 1 Taka or more, then hold it for the "
                        "analysts as mule activity.", priority=20),
    )
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 5000))
    assert answer["body"]["matched_rules"] == ["R-LATER"]
    assert answer["body"]["decision"] == "HOLD"


@pytest.mark.asyncio
async def test_default_applies_when_no_rule_matches():
    client = Client()
    rules = ruleset(rule("R-1", "The amount is 900000 Taka or more, then "
                                "decline it as card testing."))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 5000))
    assert answer["body"]["decision"] == "APPROVE"
    assert answer["body"]["reason_codes"] == ["NONE"]
    assert answer["body"]["matched_rules"] == []


@pytest.mark.asyncio
async def test_disabled_rule_is_not_compiled_or_matched():
    client = Client()
    rules = ruleset(rule("R-OFF", "The amount is 1 Taka or more, then decline "
                                  "it as card testing.", enabled=False))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 5000))
    assert answer["body"]["decision"] == "APPROVE"
    assert answer["body"]["matched_rules"] == []


@pytest.mark.asyncio
async def test_rule_priority_then_id_ordering():
    client = Client()
    rules = ruleset(
        rule("R-B", "The amount is 1000 Taka or more, then hold it for the "
                    "analysts as mule activity.", priority=20),
        rule("R-A", "The amount is 1000 Taka or more, then decline it as "
                    "card testing.", priority=10),
        rule("R-C", "The amount is 1000 Taka or more, then hold it for the "
                    "analysts as mule activity.", priority=20),
    )
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 5000))
    assert answer["body"]["matched_rules"] == ["R-A", "R-B", "R-C"]


# ---------------------------------------------------------------------------
# Rules replacement mid-night
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rules_update_replaces_ruleset():
    client = Client()
    await client.start(cfg=config(rules=ruleset(rule(
        "R-OLD", "The amount is 1000 Taka or more, then decline it as "
                 "card testing."))))
    before = await client.send(transfer(2, 5000))
    assert before["body"]["decision"] == "DECLINE"

    await client.send(rules_update(3, ruleset(rule(
        "R-NEW", "The amount is 1000 Taka or more, then hold it for the "
                 "analysts as mule activity."))))
    after = await client.send(transfer(4, 5000))
    assert after["body"]["decision"] == "HOLD"
    assert after["body"]["matched_rules"] == ["R-NEW"]


@pytest.mark.asyncio
async def test_failed_rules_update_keeps_previous_ruleset():
    client = Client()
    await client.start(cfg=config(rules=ruleset(rule(
        "R-OLD", "The amount is 1000 Taka or more, then decline it as "
                 "card testing."))))
    broken = await client.send(rules_update(3, ruleset(rule(
        "R-BAD", "This text mentions nothing the language can compile."))))
    assert broken["status"] == 422
    assert broken["body"] == {"error": "COMPILATION_FAILED"}
    after = await client.send(transfer(4, 5000))
    assert after["body"]["decision"] == "DECLINE"
    assert after["body"]["matched_rules"] == ["R-OLD"]


@pytest.mark.asyncio
async def test_failed_session_start_ruleset_returns_422():
    """A ruleset that cannot be compiled fails the SESSION_START with 422."""
    client = Client()
    broken_rules = ruleset(rule(
        "R-BAD", "The customer has a high risk score, then decline it as "
                 "card testing."))
    started = await client.start(cfg=config(rules=broken_rules))
    assert started["status"] == 422
    assert started["body"] == {"error": "COMPILATION_FAILED"}

    # The night still exists (config, accounts) but has no rules, so the
    # ruleset default applies to every event that reaches the engine.
    after = await client.send(transfer(2, 5000))
    assert after["body"]["decision"] == "APPROVE"
    assert after["body"]["reason_codes"] == ["NONE"]
    assert after["body"]["matched_rules"] == []


@pytest.mark.asyncio
async def test_duplicate_of_failed_session_start_repeats_422():
    """A 422 takes its seq's turn, and a duplicate repeats it."""
    client = Client()
    broken_rules = ruleset(rule(
        "R-BAD", "This text mentions nothing the language can compile."))
    first = await client.start(cfg=config(rules=broken_rules))
    assert first["status"] == 422
    duplicate = await client.send(session_start(cfg=config(rules=broken_rules)))
    assert duplicate["status"] == 422
    assert duplicate["body"] == {"error": "COMPILATION_FAILED"}
