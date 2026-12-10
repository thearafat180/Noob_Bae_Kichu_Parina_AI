"""Feature and built-in fact computation.

Given the ordered history of a night and the event currently under evaluation,
produce the value of every feature / built-in fact that the rule engine reads.

Only facts that an *enabled* rule of the live ruleset actually reads are
computed (see ``Session.compute_facts``).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .keywords import FEATURES, MONEY_IN_TYPES, MONEY_OUT_TYPES

__all__ = ["FeatureEngine", "parse_ts"]


def parse_ts(value: str) -> datetime:
    """Parse an ISO-8601 timestamp with a ``+06:00`` offset."""
    return datetime.fromisoformat(value)


def _hhmm(ts: datetime) -> int:
    return ts.hour


class FeatureEngine:
    """Computes features and built-in facts against a night history."""

    def __init__(self, history: List[Dict[str, Any]], accounts: Dict[str, Any]):
        # ``history`` entries carry the raw event plus derived helpers.
        self.history = history
        self.accounts = accounts

    # -- helpers -----------------------------------------------------------

    @staticmethod
    def _customer_id(event: Dict[str, Any]) -> Optional[str]:
        cust = event.get("customer")
        if isinstance(cust, dict):
            return cust.get("id")
        return None

    @staticmethod
    def _account_id(event: Dict[str, Any]) -> Optional[str]:
        return event.get("account_id")

    @staticmethod
    def _device_id(event: Dict[str, Any]) -> Optional[str]:
        return event.get("device_id")

    @staticmethod
    def _card_id(event: Dict[str, Any]) -> Optional[str]:
        return event.get("card_id")

    @staticmethod
    def _payee_id(event: Dict[str, Any]) -> Optional[str]:
        cp = event.get("counterparty")
        if isinstance(cp, dict):
            return cp.get("account_id")
        return None

    def _key_value(self, event: Dict[str, Any], key: str):
        if key == "account":
            return self._account_id(event)
        if key == "customer":
            return self._customer_id(event)
        if key == "card":
            return self._card_id(event)
        if key == "device":
            return self._device_id(event)
        if key == "payee":
            return self._payee_id(event)
        return None

    def _value_of(self, event: Dict[str, Any], field: str):
        if field == "account_id":
            return event.get("account_id")
        if field == "customer_id":
            return self._customer_id(event)
        if field == "device_id":
            return event.get("device_id")
        if field == "card_id":
            return event.get("card_id")
        if field == "agent_id":
            return event.get("agent_id")
        if field == "memo":
            return event.get("memo")
        if field == "method":
            return event.get("method")
        if field == "new_device_id":
            return event.get("new_device_id")
        return None

    # -- feature computation ------------------------------------------------

    def compute(self, name: str, current: Dict[str, Any], now: datetime):
        """Compute the value of feature ``name`` for ``current``.

        Returns ``None`` when the feature is "missing" (per spec, empty
        values are 0 for counts/sums/distinct, missing for max/latest/minutes).
        """
        spec = FEATURES.get(name)
        if spec is None:
            return None

        kind = spec["kind"]
        key = spec["key"]
        types = spec["types"]
        window = spec["window"]
        cur = spec.get("cur", False)
        value_field = spec.get("value_field")
        amount_min = spec.get("amount_min")
        amount_max = spec.get("amount_max")
        success_flag = spec.get("success")

        cur_key = self._key_value(current, key)
        if cur_key is None:
            # "If the current event has no value at the key, the feature is
            # missing."
            return None

        # Type filter, with the special "OUT" pseudo-type.
        def matches_types(event) -> bool:
            et = event.get("type")
            if "OUT" in types:
                if et in MONEY_OUT_TYPES:
                    return True
            if et in types:
                return True
            return False

        def matches_success(event) -> bool:
            if success_flag is None:
                return True
            return bool(event.get("success")) is bool(success_flag)

        def matches_amount(event) -> bool:
            amt = event.get("amount")
            if amount_min is not None and not isinstance(amt, int):
                return False
            if amount_min is not None and amt < amount_min:
                return False
            if amount_max is not None:
                if not isinstance(amt, int) or amt > amount_max:
                    return False
            return True

        def matches_new_cp(event) -> bool:
            cp = event.get("counterparty")
            if not isinstance(cp, dict):
                return False
            return cp.get("first_seen") is None

        def extra_ok(event) -> bool:
            if spec.get("require_new_counterparty") and not matches_new_cp(event):
                return False
            return True

        # ---- collect candidates ----
        candidates: List[Dict[str, Any]] = []
        for entry in self.history:
            ev = entry["event"]
            if not matches_types(ev):
                continue
            if not matches_success(ev):
                continue
            if (amount_min is not None or amount_max is not None) and not matches_amount(ev):
                continue
            if not extra_ok(ev):
                continue
            if self._key_value(ev, key) != cur_key:
                continue
            if window is not None:
                past_ts = parse_ts(ev["ts"])
                if not (now - timedelta(minutes=window) <= past_ts <= now):
                    continue
            candidates.append(ev)

        if cur:
            if matches_types(current) and matches_success(current):
                if (amount_min is None and amount_max is None) or matches_amount(current):
                    if extra_ok(current):
                        candidates.append(current)

        # ---- aggregate ----
        if kind == "count":
            return len(candidates)
        if kind == "distinct":
            vals = set()
            for ev in candidates:
                v = self._value_of(ev, value_field)
                if v is None:
                    continue
                try:
                    vals.add(v if isinstance(v, (str, int, float, bool)) else str(v))
                except TypeError:
                    vals.add(repr(v))
            return len(vals)
        if kind == "sum":
            total = 0
            for ev in candidates:
                amt = ev.get("amount")
                if not isinstance(amt, int) or isinstance(amt, bool):
                    continue
                total += amt
            return total
        if kind == "max":
            best = None
            for ev in candidates:
                amt = ev.get("amount")
                if not isinstance(amt, int) or isinstance(amt, bool):
                    continue
                if best is None or amt > best:
                    best = amt
            return best  # None == missing
        if kind == "latest":
            best_ev = None
            best_ts = None
            for ev in candidates:
                t = parse_ts(ev["ts"])
                if best_ts is None or t >= best_ts:
                    best_ts = t
                    best_ev = ev
            if best_ev is None:
                return None
            return self._value_of(best_ev, value_field)
        if kind == "mins_since":
            best_ts = None
            for ev in candidates:
                t = parse_ts(ev["ts"])
                if best_ts is None or t > best_ts:
                    best_ts = t
            if best_ts is None:
                return None
            delta = now - best_ts
            return int(delta.total_seconds() // 60)
        return None

    # -- built-in facts -----------------------------------------------------

    def builtin(
        self,
        name: str,
        current: Dict[str, Any],
        now: datetime,
        balance_before: Optional[int],
        fraud_payees: Dict[str, bool],
        beneficiary_adds: List[Dict[str, Any]],
    ):
        """Compute a built-in fact (non-feature) for ``current``."""
        etype = current.get("type")

        if name == "account.balance":
            if etype not in MONEY_OUT_TYPES:
                return None
            return balance_before

        if name == "txn.hour":
            if etype not in MONEY_OUT_TYPES:
                return None
            return now.hour

        if name == "txn.geo_is_home":
            if etype not in MONEY_OUT_TYPES:
                return None
            geo = current.get("geo")
            if geo is None:
                return None
            cust = current.get("customer") or {}
            home = cust.get("home_geo")
            if home is None:
                return None
            return geo == home

        if name == "txn.amount_pct_of_monthly_avg":
            if etype not in MONEY_OUT_TYPES:
                return None
            amount = current.get("amount")
            if not isinstance(amount, int) or isinstance(amount, bool):
                return None
            cust = current.get("customer") or {}
            avg = cust.get("avg_monthly_out")
            if not isinstance(avg, int) or isinstance(avg, bool):
                return None
            denom = max(1, avg)
            return (amount * 100) // denom

        if etype != "TRANSFER":
            return None

        cp = current.get("counterparty") or {}

        if name == "counterparty.is_new":
            if "first_seen" not in cp:
                return None
            return cp.get("first_seen") is None

        if name == "counterparty.first_seen_days":
            first_seen = cp.get("first_seen")
            if first_seen is None:
                return None
            try:
                fs = datetime.fromisoformat(first_seen).date()
            except ValueError:
                return None
            return (now.date() - fs).days

        if name == "counterparty.confirmed_fraud":
            payee = cp.get("account_id")
            if payee is None:
                return None
            return bool(fraud_payees.get(payee, False))

        if name == "counterparty.mins_since_beneficiary_add":
            payee = cp.get("account_id")
            if payee is None:
                return None
            cust_id = self._customer_id(current)
            best = None
            for add in beneficiary_adds:
                ben = add.get("beneficiary") or {}
                if ben.get("account_id") != payee:
                    continue
                if cust_id is not None and self._customer_id(add) != cust_id:
                    continue
                t = parse_ts(add["ts"])
                if best is None or t > best:
                    best = t
            if best is None:
                return None
            delta = now - best
            return int(delta.total_seconds() // 60)

        return None
