"""Shared helpers for the Night Watch test suite."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from nightwatch.service import NightWatchService  # noqa: E402

TS0 = "2026-12-10T22:00:00+06:00"


def minutes(n: int) -> str:
    """Timestamp ``n`` minutes after the start of the night."""
    from datetime import datetime, timedelta

    base = datetime.fromisoformat(TS0)
    return (base + timedelta(minutes=n)).isoformat()


CUSTOMER = {
    "id": "C-1",
    "segment": "SALARIED",
    "age_band": "26-35",
    "account_age_days": 900,
    "last_active_days": 2,
    "avg_monthly_out": 40000,
    "home_geo": "Dhaka",
}


def customer(**overrides) -> Dict[str, Any]:
    cust = dict(CUSTOMER)
    cust.update(overrides)
    return cust


def ruleset(*rules, default_decision: str = "APPROVE",
            default_reason: str = "NONE", version: str = "R-1") -> Dict[str, Any]:
    return {
        "version": version,
        "default": {"decision": default_decision, "reason": default_reason},
        "rules": list(rules),
    }


def rule(rid: str, text: str, priority: int = 10,
         enabled: bool = True) -> Dict[str, Any]:
    return {
        "id": rid,
        "priority": priority,
        "enabled": enabled,
        "text": text,
    }


def config(accounts: Optional[List[Dict[str, Any]]] = None,
           rules: Optional[Dict[str, Any]] = None,
           hold_capacity_per_hour: int = 5,
           gap_timeout_ms: int = 1500) -> Dict[str, Any]:
    if accounts is None:
        accounts = [
            {"account_id": "A-1", "customer_id": "C-1", "balance": 100000},
            {"account_id": "A-2", "customer_id": "C-2", "balance": 50000},
        ]
    if rules is None:
        rules = ruleset()
    return {
        "night_start": TS0,
        "night_end": "2026-12-11T04:00:00+06:00",
        "hold_capacity_per_hour": hold_capacity_per_hour,
        "gap_timeout_ms": gap_timeout_ms,
        "accounts": accounts,
        "rules": rules,
    }


def session_start(session_id: str = "S-1", seq: int = 1,
                  cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {
        "session_id": session_id,
        "seq": seq,
        "type": "SESSION_START",
        "ts": TS0,
        "received_at": TS0,
        "config": cfg if cfg is not None else config(),
    }


def envelope(session_id: str, seq: int, etype: str, ts: Optional[str] = None,
             **fields) -> Dict[str, Any]:
    event = {
        "session_id": session_id,
        "seq": seq,
        "type": etype,
        "ts": ts or minutes(seq),
        "received_at": minutes(seq),
    }
    event.update(fields)
    return event


def transfer(seq: int, amount: int, account_id: str = "A-1",
             rail: str = "NPSB", cp_account: str = "X-1",
             first_seen: Optional[str] = None, ts: Optional[str] = None,
             session_id: str = "S-1", device: str = "D-1",
             geo: str = "Dhaka", memo: Optional[str] = None,
             cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    event = envelope(
        session_id, seq, "TRANSFER", ts,
        customer=cust or customer(),
        account_id=account_id,
        amount=amount,
        rail=rail,
        device_id=device,
        geo=geo,
        counterparty={
            "account_id": cp_account,
            "bank": "Eastern Bank",
            "name": "Payee",
            "first_seen": first_seen,
        },
    )
    if memo is not None:
        event["memo"] = memo
    return event


def mfs_cashout(seq: int, amount: int, account_id: str = "A-1",
                agent_id: str = "AG-1", ts: Optional[str] = None,
                session_id: str = "S-1", cust: Optional[Dict[str, Any]] = None
                ) -> Dict[str, Any]:
    return envelope(
        session_id, seq, "MFS_CASHOUT", ts,
        customer=cust or customer(),
        account_id=account_id,
        amount=amount,
        agent_id=agent_id,
        geo="Dhaka",
    )


def card_txn(seq: int, amount: int, card_id: str = "CARD-1",
              account_id: str = "A-1", ts: Optional[str] = None,
              session_id: str = "S-1", category: str = "grocery",
              cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return envelope(
        session_id, seq, "CARD_TXN", ts,
        customer=cust or customer(),
        account_id=account_id,
        amount=amount,
        card_id=card_id,
        merchant={"id": "M-1", "category": category, "country": "BD"},
        entry_mode="POS",
    )


def bill_pay(seq: int, amount: int, account_id: str = "A-1",
             ts: Optional[str] = None, session_id: str = "S-1",
             cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return envelope(
        session_id, seq, "BILL_PAY", ts,
        customer=cust or customer(),
        account_id=account_id,
        amount=amount,
        biller_category="utility",
    )


def login(seq: int, success: bool = True, device: str = "D-1",
          ts: Optional[str] = None, session_id: str = "S-1",
          cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return envelope(
        session_id, seq, "LOGIN", ts,
        customer=cust or customer(),
        device_id=device,
        geo="Dhaka",
        success=success,
    )


def sim_swap(seq: int, ts: Optional[str] = None, session_id: str = "S-1",
             cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return envelope(session_id, seq, "SIM_SWAP", ts, customer=cust or customer())


def password_reset(seq: int, method: str = "SMS_OTP",
                   ts: Optional[str] = None, session_id: str = "S-1",
                   cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return envelope(
        session_id, seq, "PASSWORD_RESET", ts,
        customer=cust or customer(),
        device_id="D-1",
        method=method,
    )


def device_change(seq: int, old_device: str = "D-1", new_device: str = "D-2",
                  ts: Optional[str] = None, session_id: str = "S-1",
                  cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return envelope(
        session_id, seq, "DEVICE_CHANGE", ts,
        customer=cust or customer(),
        old_device_id=old_device,
        new_device_id=new_device,
    )


def beneficiary_add(seq: int, account: str = "X-1", ts: Optional[str] = None,
                    session_id: str = "S-1",
                    cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return envelope(
        session_id, seq, "BENEFICIARY_ADD", ts,
        customer=cust or customer(),
        beneficiary={"account_id": account, "bank": "Eastern Bank", "name": "P"},
    )


def salary(seq: int, amount: int, account_id: str = "A-1",
           ts: Optional[str] = None, session_id: str = "S-1",
           cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return envelope(
        session_id, seq, "SALARY_CREDIT", ts,
        customer=cust or customer(),
        account_id=account_id,
        amount=amount,
        source="ACME LTD",
    )


def remittance(seq: int, amount: int, account_id: str = "A-1",
               ts: Optional[str] = None, session_id: str = "S-1",
               cust: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return envelope(
        session_id, seq, "REMITTANCE_IN", ts,
        customer=cust or customer(),
        account_id=account_id,
        amount=amount,
        source_country="UAE",
    )


def analyst_verdict(seq: int, ref_seq: int, verdict: str = "FRAUD",
                    ts: Optional[str] = None, session_id: str = "S-1"
                    ) -> Dict[str, Any]:
    return envelope(session_id, seq, "ANALYST_VERDICT", ts,
                    ref_seq=ref_seq, verdict=verdict)


def rules_update(seq: int, rules: Dict[str, Any], ts: Optional[str] = None,
                 session_id: str = "S-1") -> Dict[str, Any]:
    return envelope(session_id, seq, "RULES_UPDATE", ts, rules=rules)


class Client:
    """Drives a :class:`NightWatchService` over raw bodies."""

    def __init__(self) -> None:
        self.service = NightWatchService()

    async def send(self, event: Any) -> Dict[str, Any]:
        body = event if isinstance(event, (bytes, str)) else json.dumps(event)
        if isinstance(body, str):
            body = body.encode("utf-8")
        answer = await self.service.handle(body)
        return {"status": answer.status, "body": answer.body}

    async def start(self, **kwargs) -> Dict[str, Any]:
        return await self.send(session_start(**kwargs))

    async def seqs(self, events: List[Any]) -> List[Dict[str, Any]]:
        return [await self.send(e) for e in events]
