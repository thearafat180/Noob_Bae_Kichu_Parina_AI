"""Ordering, gap timeout, idempotency and isolation."""

from __future__ import annotations

import asyncio

import pytest

from tests.helpers import (
    Client,
    analyst_verdict,
    config,
    customer,
    login,
    minutes,
    rule,
    ruleset,
    salary,
    session_start,
    sim_swap,
    transfer,
)

ACK = {"decision": "ACK", "reason_codes": ["NONE"], "matched_rules": [],
       "actions": []}


# ---------------------------------------------------------------------------
# Idempotency
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_duplicate_event_repeats_the_first_answer():
    client = Client()
    await client.start()
    first = await client.send(transfer(2, 1000))
    second = await client.send(transfer(2, 1000))
    assert second["status"] == first["status"]
    assert second["body"] == first["body"]


@pytest.mark.asyncio
async def test_duplicate_ignores_received_at():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    first = await client.send(event)
    echo = dict(event)
    echo["received_at"] = "2026-12-10T23:59:59+06:00"
    second = await client.send(echo)
    assert second["status"] == 200
    assert second["body"] == first["body"]


@pytest.mark.asyncio
async def test_duplicate_does_not_double_spend():
    client = Client()
    await client.start()
    await client.send(transfer(2, 30000))
    await client.send(transfer(2, 30000))
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-1") == 70000


@pytest.mark.asyncio
async def test_same_seq_different_payload_is_mismatch():
    client = Client()
    await client.start()
    await client.send(transfer(2, 1000))
    answer = await client.send(transfer(2, 2000))
    assert answer["status"] == 409
    assert answer["body"] == {"error": "PAYLOAD_MISMATCH"}


@pytest.mark.asyncio
async def test_duplicate_of_422_repeats_422():
    client = Client()
    await client.start(cfg=config(rules=ruleset()))
    broken = {"session_id": "S-1", "seq": 2, "type": "RULES_UPDATE",
              "ts": "2026-12-10T22:01:00+06:00",
              "received_at": "2026-12-10T22:01:00+06:00",
              "rules": ruleset(rule("R-BAD", "nothing compilable here"))}
    first = await client.send(broken)
    assert first["status"] == 422
    second = await client.send(broken)
    assert second["status"] == 422
    assert second["body"] == {"error": "COMPILATION_FAILED"}


# ---------------------------------------------------------------------------
# Ordering
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_out_of_order_events_are_processed_in_seq_order():
    client = Client()
    await client.start()
    # Send seq 3 before seq 2; both must get their own answers and the
    # history must be in seq order.
    three = asyncio.create_task(client.send(sim_swap(3)))
    await asyncio.sleep(0)
    two = asyncio.create_task(client.send(login(2)))
    a2 = await two
    a3 = await three
    assert a2["status"] == 200
    assert a3["status"] == 200
    sess = client.service.store.get("S-1")
    seqs = [e["event"]["seq"] for e in sess.history]
    assert seqs == sorted(seqs)


@pytest.mark.asyncio
async def test_later_event_sees_earlier_history_despite_arrival_order():
    client = Client()
    rules = ruleset(rule(
        "R-ATO",
        "The customer's SIM was swapped 60 minutes ago or less, then hold it "
        "for the analysts as an account takeover.",
    ))
    await client.start(cfg=config(rules=rules))
    # seq 3 (transfer) arrives before seq 2 (sim swap).
    three = asyncio.create_task(client.send(transfer(3, 1000, ts=minutes(3))))
    await asyncio.sleep(0)
    two = asyncio.create_task(client.send(sim_swap(2, ts=minutes(2))))
    await two
    a3 = await three
    assert a3["body"]["decision"] == "HOLD"
    assert a3["body"]["reason_codes"] == ["ACCOUNT_TAKEOVER"]


@pytest.mark.asyncio
async def test_missing_event_slot_is_given_up_after_gap_timeout():
    client = Client()
    await client.start()
    # seq 2 never arrives; seq 3 must still be answered after the gap timeout.
    started = asyncio.get_event_loop().time()
    answer = await client.send(transfer(3, 1000))
    elapsed = asyncio.get_event_loop().time() - started
    assert answer["status"] == 200
    assert answer["body"]["decision"] == "APPROVE"
    assert 1.4 < elapsed < 4.0


@pytest.mark.asyncio
async def test_late_copy_of_given_up_event_is_stale():
    client = Client()
    await client.start()
    await client.send(transfer(3, 1000))
    late = await client.send(transfer(2, 1000))
    assert late["status"] == 409
    assert late["body"] == {"error": "STALE_SEQ"}


@pytest.mark.asyncio
async def test_event_arriving_within_gap_timeout_is_processed():
    client = Client()
    await client.start()
    three = asyncio.create_task(client.send(transfer(3, 1000)))
    await asyncio.sleep(0.1)
    two = asyncio.create_task(client.send(login(2)))
    a2 = await two
    a3 = await three
    assert a2["status"] == 200
    assert a3["status"] == 200
    sess = client.service.store.get("S-1")
    assert [e["event"]["seq"] for e in sess.history] == [1, 2, 3]


@pytest.mark.asyncio
async def test_burst_of_thirty_events_against_one_account():
    client = Client()
    await client.start()
    events = [transfer(seq, 1000) for seq in range(2, 32)]
    answers = await asyncio.gather(*[client.send(e) for e in events])
    assert all(a["status"] == 200 for a in answers)
    sess = client.service.store.get("S-1")
    # 30 debits of 1000 from an opening balance of 100000.
    assert sess.available_balance("A-1") == 70000
    balances = [a["body"]["balance_after"] for a in answers]
    assert len(set(balances)) == 30  # every debit was distinct


@pytest.mark.asyncio
async def test_concurrent_sessions_are_isolated():
    client = Client()
    await client.start(session_id="S-A")
    await client.start(session_id="S-B")
    await client.seqs([transfer(2, 1000, session_id="S-A"),
                        transfer(2, 5000, session_id="S-B")])
    a = client.service.store.get("S-A")
    b = client.service.store.get("S-B")
    assert a.available_balance("A-1") == 99000
    assert b.available_balance("A-1") == 95000
    assert len(a.history) == 2
    assert len(b.history) == 2


@pytest.mark.asyncio
async def test_out_of_order_across_sessions_runs_concurrently():
    client = Client()
    await client.start(session_id="S-A")
    await client.start(session_id="S-B")
    results = await asyncio.gather(
        client.send(transfer(3, 1000, session_id="S-A")),
        client.send(transfer(2, 1000, session_id="S-B")),
    )
    assert all(r["status"] == 200 for r in results)


# ---------------------------------------------------------------------------
# Verdict bookkeeping
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_verdict_for_future_event_has_no_effect():
    client = Client()
    await client.start()
    await client.send(analyst_verdict(2, 99, "FRAUD"))
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-1") == 100000


@pytest.mark.asyncio
async def test_repeated_verdicts_change_nothing_more():
    client = Client()
    rules = ruleset(rule(
        "R-HOLD", "The amount is 1000 Taka or more, then hold it for the "
                  "analysts as mule activity.",
    ))
    await client.start(cfg=config(rules=rules))
    await client.send(transfer(2, 30000))
    await client.send(analyst_verdict(3, 2, "FRAUD"))
    await client.send(analyst_verdict(4, 2, "LEGIT"))
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-1") == 100000
