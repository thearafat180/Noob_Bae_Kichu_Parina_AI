"""Feature engine and built-in facts."""

from __future__ import annotations

import pytest

from tests.helpers import (
    Client,
    beneficiary_add,
    bill_pay,
    card_txn,
    config,
    customer,
    device_change,
    envelope,
    login,
    mfs_cashout,
    minutes,
    password_reset,
    rule,
    ruleset,
    salary,
    sim_swap,
    transfer,
)


def _facts_of(client: Client, answer) -> dict:
    return answer["body"].get("facts") or {}


# ---------------------------------------------------------------------------
# Counts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_out_count_window():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The number of outgoing payments (transfers, MFS cash-outs, card "
        "payments or bill payments) from the same account in the 10 minutes "
        "before this one is 2 or more, then decline it as card testing.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(bill_pay(2, 1000, ts=minutes(2)))
    await client.send(card_txn(3, 1000, ts=minutes(3)))
    answer = await client.send(transfer(4, 1000, ts=minutes(4)))
    assert answer["body"]["decision"] == "DECLINE"
    assert answer["body"]["facts"]["f.out_count_10m"] == 2


@pytest.mark.asyncio
async def test_out_count_window_excludes_older_events():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The number of outgoing payments (transfers, MFS cash-outs, card "
        "payments or bill payments) from the same account in the 10 minutes "
        "before this one is 2 or more, then decline it as card testing.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(bill_pay(2, 1000, ts=minutes(1)))
    await client.send(card_txn(3, 1000, ts=minutes(2)))
    answer = await client.send(transfer(4, 1000, ts=minutes(40)))
    assert answer["body"]["decision"] == "APPROVE"
    assert answer["body"]["facts"]["f.out_count_10m"] == 0


@pytest.mark.asyncio
async def test_out_count_is_per_account():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The number of outgoing payments (transfers, MFS cash-outs, card "
        "payments or bill payments) from the same account in the 10 minutes "
        "before this one is 1 or more, then decline it as card testing.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(card_txn(2, 1000, account_id="A-2", ts=minutes(2)))
    answer = await client.send(transfer(3, 1000, account_id="A-1", ts=minutes(3)))
    assert answer["body"]["facts"]["f.out_count_10m"] == 0


@pytest.mark.asyncio
async def test_card_count_is_per_card():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The number of card transactions on the same card in the 10 minutes "
        "before this one is 1 or more, then decline it as card testing.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(card_txn(2, 100, card_id="CARD-1", ts=minutes(2)))
    answer = await client.send(card_txn(3, 100, card_id="CARD-2", ts=minutes(3)))
    assert answer["body"]["facts"]["f.card_count_10m"] == 0


@pytest.mark.asyncio
async def test_small_card_count():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The number of card transactions of 100 Taka or less on the same card "
        "in the 10 minutes before this one is 2 or more, then decline it as "
        "card testing.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(card_txn(2, 50, ts=minutes(2)))
    await client.send(card_txn(3, 100, ts=minutes(3)))
    answer = await client.send(card_txn(4, 20, ts=minutes(4)))
    assert answer["body"]["facts"]["f.small_card_10m"] == 2


@pytest.mark.asyncio
async def test_failed_logins_count():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The customer has failed to log in 2 or more times in the 45 minutes "
        "before this event, then hold it for the analysts as an account "
        "takeover.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(login(2, success=False, ts=minutes(2)))
    await client.send(login(3, success=False, ts=minutes(3)))
    answer = await client.send(transfer(4, 1000, ts=minutes(4)))
    assert answer["body"]["decision"] == "HOLD"
    assert answer["body"]["facts"]["f.failed_logins_45m"] == 2


@pytest.mark.asyncio
async def test_failed_logins_only_counts_failures():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The customer has failed to log in 1 or more times in the 45 minutes "
        "before this event, then hold it for the analysts as an account "
        "takeover.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(login(2, success=True, ts=minutes(2)))
    answer = await client.send(transfer(3, 1000, ts=minutes(3)))
    assert answer["body"]["decision"] == "APPROVE"
    assert answer["body"]["facts"]["f.failed_logins_45m"] == 0


# ---------------------------------------------------------------------------
# Sums and maxima
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_out_sum_window():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The total amount of outgoing payments (transfers, MFS cash-outs, "
        "card payments or bill payments) from the same account in the 30 "
        "minutes before this one is 12000 Taka or more, then hold it for the "
        "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(bill_pay(2, 5000, ts=minutes(2)))
    await client.send(card_txn(3, 8000, ts=minutes(3)))
    answer = await client.send(transfer(4, 1000, ts=minutes(4)))
    assert answer["body"]["decision"] == "HOLD"
    assert answer["body"]["facts"]["f.out_sum_30m"] == 13000


@pytest.mark.asyncio
async def test_card_max_is_missing_when_empty():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The largest card payment on the same card in the 30 minutes before "
        "this one is 5000 Taka or more, then decline it as card testing.",
    ))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(card_txn(2, 100, ts=minutes(2)))
    assert answer["body"]["facts"]["f.card_max_30m"] is None


@pytest.mark.asyncio
async def test_card_max_includes_current_event():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The largest card payment on the same card in the 120 minutes before "
        "this one is 5000 Taka or more, then decline it as card testing.",
    ))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(card_txn(2, 9000, ts=minutes(2)))
    assert answer["body"]["decision"] == "DECLINE"
    assert answer["body"]["facts"]["f.card_max_120m"] == 9000


# ---------------------------------------------------------------------------
# Distinct counts / fan-in
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_distinct_agents():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The number of distinct agents used for MFS cash-outs from the same "
        "account in the 90 minutes before this one is 2 or more, then hold it "
        "for the analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(mfs_cashout(2, 500, agent_id="AG-1", ts=minutes(2)))
    await client.send(mfs_cashout(3, 500, agent_id="AG-2", ts=minutes(3)))
    answer = await client.send(mfs_cashout(4, 500, agent_id="AG-3", ts=minutes(4)))
    assert answer["body"]["decision"] == "HOLD"
    assert answer["body"]["facts"]["f.agents_90m"] == 3


@pytest.mark.asyncio
async def test_distinct_senders_to_payee():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The number of distinct senders that have sent money to the same payee "
        "in the 30 minutes before this one is 2 or more, then hold it for the "
        "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 500, cp_account="X-7", ts=minutes(2)))
    await client.send(transfer(3, 500, cp_account="X-7", account_id="A-2",
                               cust=customer(id="C-2"), ts=minutes(3)))
    answer = await client.send(transfer(4, 500, cp_account="X-7", ts=minutes(4)))
    # Distinct sending accounts: A-1 and A-2 (the third transfer repeats A-1).
    assert answer["body"]["facts"]["f.cp_senders_30m"] == 2


# ---------------------------------------------------------------------------
# Minutes since
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mins_since_sim_swap():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The minutes since the customer's latest SIM swap is 60 or less, then "
        "hold it for the analysts as an account takeover.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(sim_swap(2, ts=minutes(2)))
    answer = await client.send(transfer(3, 1000, ts=minutes(17)))
    assert answer["body"]["facts"]["f.mins_since_sim_swap"] == 15


@pytest.mark.asyncio
async def test_mins_since_login_only_counts_success():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The minutes since the customer's latest successful login is 30 or "
        "less, then hold it for the analysts as an account takeover.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(login(2, success=True, ts=minutes(2)))
    await client.send(login(3, success=False, ts=minutes(3)))
    answer = await client.send(transfer(4, 1000, ts=minutes(4)))
    assert answer["body"]["facts"]["f.mins_since_login"] == 2


@pytest.mark.asyncio
async def test_mins_since_reset():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The minutes since the customer's latest password reset is 30 or less, "
        "then hold it for the analysts as an account takeover.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(password_reset(2, ts=minutes(2)))
    answer = await client.send(transfer(3, 1000, ts=minutes(10)))
    assert answer["body"]["facts"]["f.mins_since_reset"] == 8


@pytest.mark.asyncio
async def test_last_reset_method():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        'The method of the latest password reset is "CALL_CENTER", then hold '
        "it for the analysts as a social engineering scam.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(password_reset(2, method="CALL_CENTER", ts=minutes(2)))
    answer = await client.send(transfer(3, 1000, ts=minutes(3)))
    assert answer["body"]["facts"]["f.last_reset_method"] == "CALL_CENTER"
    assert answer["body"]["decision"] == "HOLD"


# ---------------------------------------------------------------------------
# Memos
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_last_memo():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        'The memo of the latest transfer from the same account is "gift", '
        "then hold it for the analysts as a social engineering scam.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 1000, memo="gift", ts=minutes(2)))
    answer = await client.send(transfer(3, 1000, ts=minutes(3)))
    assert answer["body"]["facts"]["f.last_memo"] == "gift"


@pytest.mark.asyncio
async def test_last_memo_is_missing_when_no_memo():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        'The memo of the latest transfer from the same account is "gift", '
        "then hold it for the analysts as a social engineering scam.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 1000, ts=minutes(2)))
    answer = await client.send(transfer(3, 1000, ts=minutes(3)))
    assert answer["body"]["facts"]["f.last_memo"] is None


@pytest.mark.asyncio
async def test_contains_any_is_case_insensitive():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        'The memo of the latest transfer from the same account contains any of '
        'these, ignoring case: "INVEST", "BONUS", then hold it for the '
        "analysts as a social engineering scam.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 1000, memo="invest bonus", ts=minutes(2)))
    answer = await client.send(transfer(3, 1000, ts=minutes(3)))
    assert answer["body"]["decision"] == "HOLD"


# ---------------------------------------------------------------------------
# Built-in facts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_builtin_account_balance():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The available balance of the account is 50000 Taka or less, then hold "
        "it for the analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 1000))
    assert answer["body"]["facts"]["account.balance"] == 100000


@pytest.mark.asyncio
async def test_builtin_txn_hour():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The hour of the day of the event is 22, then hold it for the analysts "
        "as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 1000))
    assert answer["body"]["facts"]["txn.hour"] == 22


@pytest.mark.asyncio
async def test_builtin_geo_is_home():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The event's geo is the customer's home geo, then hold it for the "
        "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    same = await client.send(transfer(2, 1000, geo="Dhaka"))
    assert same["body"]["facts"]["txn.geo_is_home"] is True
    other = await client.send(transfer(3, 1000, geo="Chattogram"))
    assert other["body"]["facts"]["txn.geo_is_home"] is False


@pytest.mark.asyncio
async def test_builtin_amount_pct_of_monthly_avg():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The amount as a percentage of the customer's average monthly "
        "outgoing is 100 or more, then hold it for the analysts as mule "
        "activity.",
    ))
    await client.start(cfg=config(rules=rules))
    # avg_monthly_out is 40000, so 40000 is 100%.
    answer = await client.send(transfer(2, 40000))
    assert answer["body"]["facts"]["txn.amount_pct_of_monthly_avg"] == 100


@pytest.mark.asyncio
async def test_builtin_counterparty_is_new():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The transfer is to a payee this customer has never paid before, then "
        "hold it for the analysts as an account takeover.",
    ))
    await client.start(cfg=config(rules=rules))
    new = await client.send(transfer(2, 1000, first_seen=None))
    assert new["body"]["facts"]["counterparty.is_new"] is True
    known = await client.send(transfer(3, 1000, first_seen="2026-11-01"))
    assert known["body"]["facts"]["counterparty.is_new"] is False


@pytest.mark.asyncio
async def test_builtin_counterparty_first_seen_days():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The number of days since the customer first paid this payee is 30 or "
        "less, then hold it for the analysts as an account takeover.",
    ))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 1000, first_seen="2026-11-25"))
    assert answer["body"]["facts"]["counterparty.first_seen_days"] == 15


@pytest.mark.asyncio
async def test_builtin_confirmed_fraud():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The payee is a confirmed fraudster, then decline it as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 1000, cp_account="X-5"))
    await client.send({
        "session_id": "S-1", "seq": 3, "type": "ANALYST_VERDICT",
        "ts": minutes(3), "received_at": minutes(3),
        "ref_seq": 2, "verdict": "FRAUD",
    })
    answer = await client.send(transfer(4, 1000, cp_account="X-5"))
    assert answer["body"]["facts"]["counterparty.confirmed_fraud"] is True
    assert answer["body"]["decision"] == "DECLINE"


@pytest.mark.asyncio
async def test_builtin_mins_since_beneficiary_add():
    client = Client()
    rules = ruleset(rule(
        "R-1",
        "The number of minutes since the customer last added this payee as a "
        "beneficiary is 30 or less, then hold it for the analysts as a social "
        "engineering scam.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(beneficiary_add(2, account="X-3", ts=minutes(2)))
    answer = await client.send(transfer(3, 1000, cp_account="X-3", ts=minutes(12)))
    assert answer["body"]["facts"]["counterparty.mins_since_beneficiary_add"] == 10


# ---------------------------------------------------------------------------
# Facts dict shape
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_facts_exclude_event_fields():
    client = Client()
    rules = ruleset(rule(
        "R-1", "The amount is 1000 Taka or more, then decline it as card "
               "testing.",
    ))
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 5000))
    assert answer["body"]["facts"] == {}


@pytest.mark.asyncio
async def test_facts_only_contain_facts_read_by_enabled_rules():
    client = Client()
    rules = ruleset(
        rule("R-1", "The minutes since the customer's latest SIM swap is 60 or "
                    "less, then hold it for the analysts as an account "
                    "takeover."),
        rule("R-2", "The number of outgoing payments (transfers, MFS "
                    "cash-outs, card payments or bill payments) from the same "
                    "account in the 10 minutes before this one is 1 or more, "
                    "then decline it as card testing.", priority=20),
    )
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 1000))
    facts = answer["body"]["facts"]
    assert "f.mins_since_sim_swap" in facts
    assert "f.out_count_10m" in facts
    assert "event.amount" not in facts


@pytest.mark.asyncio
async def test_facts_appear_in_evaluation_order():
    client = Client()
    rules = ruleset(
        rule("R-1", "The number of outgoing payments (transfers, MFS "
                    "cash-outs, card payments or bill payments) from the same "
                    "account in the 10 minutes before this one is 1 or more, "
                    "then decline it as card testing."),
        rule("R-2", "The minutes since the customer's latest SIM swap is 60 or "
                    "less, then hold it for the analysts as an account "
                    "takeover.", priority=20),
    )
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 1000))
    keys = list(answer["body"]["facts"].keys())
    assert keys.index("f.out_count_10m") < keys.index("f.mins_since_sim_swap")


@pytest.mark.asyncio
async def test_disabled_rule_facts_are_not_reported():
    client = Client()
    rules = ruleset(
        rule("R-ON", "The minutes since the customer's latest SIM swap is 60 "
                     "or less, then hold it for the analysts as an account "
                     "takeover."),
        rule("R-OFF", "The number of outgoing payments (transfers, MFS "
                      "cash-outs, card payments or bill payments) from the "
                      "same account in the 10 minutes before this one is 1 or "
                      "more, then decline it as card testing.", priority=20,
             enabled=False),
    )
    await client.start(cfg=config(rules=rules))
    answer = await client.send(transfer(2, 1000))
    facts = answer["body"]["facts"]
    assert "f.mins_since_sim_swap" in facts
    assert "f.out_count_10m" not in facts
