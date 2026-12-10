"""Validation and error responses."""

from __future__ import annotations

import json

import pytest

from tests.helpers import (
    Client,
    config,
    customer,
    ruleset,
    salary,
    session_start,
    transfer,
)


@pytest.mark.asyncio
async def test_malformed_json():
    client = Client()
    answer = await client.send(b"{not json")
    assert answer["status"] == 400
    assert answer["body"] == {"error": "MALFORMED_JSON"}


@pytest.mark.asyncio
async def test_json_array_is_malformed():
    client = Client()
    answer = await client.send(b"[1,2,3]")
    assert answer["status"] == 400
    assert answer["body"] == {"error": "MALFORMED_JSON"}


@pytest.mark.asyncio
async def test_unknown_type():
    client = Client()
    await client.start()
    answer = await client.send({"session_id": "S-1", "seq": 2, "type": "NOPE",
                                "ts": "2026-12-10T22:00:00+06:00"})
    assert answer["status"] == 400
    assert answer["body"] == {"error": "UNKNOWN_TYPE"}


@pytest.mark.asyncio
async def test_unknown_session():
    client = Client()
    answer = await client.send(transfer(2, 1000, session_id="S-NOPE"))
    assert answer["status"] == 400
    assert answer["body"] == {"error": "UNKNOWN_SESSION"}


@pytest.mark.asyncio
async def test_missing_field():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    del event["amount"]
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "MISSING_FIELD"}


@pytest.mark.asyncio
async def test_null_field_is_missing():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    event["amount"] = None
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "MISSING_FIELD"}


@pytest.mark.asyncio
async def test_non_integer_amount_is_invalid():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    event["amount"] = 1000.5
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "INVALID_FIELD"}


@pytest.mark.asyncio
async def test_non_positive_amount_is_invalid():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    event["amount"] = 0
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "INVALID_FIELD"}


@pytest.mark.asyncio
async def test_unknown_rail_is_invalid():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    event["rail"] = "CARRIER_PIGEON"
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "INVALID_FIELD"}


@pytest.mark.asyncio
async def test_malformed_timestamp_is_invalid():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    event["ts"] = "not-a-timestamp"
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "INVALID_FIELD"}


@pytest.mark.asyncio
async def test_boolean_amount_is_invalid():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    event["amount"] = True
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "INVALID_FIELD"}


@pytest.mark.asyncio
async def test_unknown_account():
    client = Client()
    await client.start()
    answer = await client.send(transfer(2, 1000, account_id="A-NOPE"))
    assert answer["status"] == 400
    assert answer["body"] == {"error": "UNKNOWN_ACCOUNT"}


@pytest.mark.asyncio
async def test_unknown_internal_counterparty_account():
    client = Client()
    await client.start()
    answer = await client.send(transfer(2, 1000, rail="INTERNAL",
                                        cp_account="A-NOPE"))
    assert answer["status"] == 400
    assert answer["body"] == {"error": "UNKNOWN_ACCOUNT"}


@pytest.mark.asyncio
async def test_external_counterparty_account_is_allowed():
    client = Client()
    await client.start()
    answer = await client.send(transfer(2, 1000, cp_account="X-999"))
    assert answer["status"] == 200


@pytest.mark.asyncio
async def test_invalid_event_does_not_take_its_seq():
    client = Client()
    await client.start()
    bad = transfer(2, 1000)
    bad["amount"] = -5
    answer = await client.send(bad)
    assert answer["status"] == 400
    # A valid event with the same seq may still arrive.
    good = await client.send(transfer(2, 1000))
    assert good["status"] == 200
    assert good["body"]["decision"] == "APPROVE"


@pytest.mark.asyncio
async def test_invalid_event_changes_no_state():
    client = Client()
    await client.start()
    bad = transfer(2, 1000)
    bad["rail"] = "NOPE"
    await client.send(bad)
    sess = client.service.store.get("S-1")
    assert sess.available_balance("A-1") == 100000
    assert len(sess.history) == 1  # only the SESSION_START


@pytest.mark.asyncio
async def test_extra_unknown_fields_are_ignored():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    event["surprise"] = {"nested": [1, 2, 3]}
    event["another"] = "value"
    answer = await client.send(event)
    assert answer["status"] == 200


@pytest.mark.asyncio
async def test_missing_first_seen_key_is_missing_field():
    client = Client()
    await client.start()
    event = transfer(2, 1000)
    del event["counterparty"]["first_seen"]
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "MISSING_FIELD"}


@pytest.mark.asyncio
async def test_null_first_seen_is_allowed():
    client = Client()
    await client.start()
    event = transfer(2, 1000, first_seen=None)
    answer = await client.send(event)
    assert answer["status"] == 200


@pytest.mark.asyncio
async def test_unknown_customer_segment_is_invalid():
    client = Client()
    await client.start()
    event = transfer(2, 1000, cust=customer(segment="ROBOTS"))
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "INVALID_FIELD"}


@pytest.mark.asyncio
async def test_bad_verdict_value_is_invalid():
    client = Client()
    await client.start()
    event = {"session_id": "S-1", "seq": 2, "type": "ANALYST_VERDICT",
             "ts": "2026-12-10T22:01:00+06:00",
             "received_at": "2026-12-10T22:01:00+06:00",
             "ref_seq": 1, "verdict": "MAYBE"}
    answer = await client.send(event)
    assert answer["status"] == 400
    assert answer["body"] == {"error": "INVALID_FIELD"}


@pytest.mark.asyncio
async def test_unknown_account_on_money_in():
    client = Client()
    await client.start()
    answer = await client.send(salary(2, 1000, account_id="A-NOPE"))
    assert answer["status"] == 400
    assert answer["body"] == {"error": "UNKNOWN_ACCOUNT"}
