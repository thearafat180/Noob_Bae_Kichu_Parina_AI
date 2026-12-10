"""Per-session state: ledger, history, ruleset, and the decision pipeline."""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from .compiler import CompilationError, compile_ruleset
from .features import FeatureEngine, parse_ts
from .keywords import (
    ALL_FACTS,
    BUILTIN_FACTS,
    DECISION_SEVERITY,
    FEATURES,
    MONEY_IN_TYPES,
    MONEY_OUT_TYPES,
)

__all__ = ["Session", "SessionError", "Answer"]

ACK_BODY = {
    "decision": "ACK",
    "reason_codes": ["NONE"],
    "matched_rules": [],
    "actions": [],
}


class SessionError(Exception):
    """An error response (status + code) for an event."""

    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


class Answer:
    """The outcome of handling one event."""

    __slots__ = ("status", "body", "code")

    def __init__(self, status: int, body: Optional[Dict[str, Any]] = None,
                 code: Optional[str] = None):
        self.status = status
        self.body = body
        self.code = code


def _canonical_payload(event: Dict[str, Any]) -> str:
    """Canonical JSON of an event for duplicate detection.

    ``received_at`` is excluded (it is network arrival time).
    """
    stripped = {k: v for k, v in event.items() if k != "received_at"}
    return json.dumps(stripped, sort_keys=True, ensure_ascii=False, default=str)


class Session:
    """All state for one night."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.lock = asyncio.Lock()

        # --- configuration ---
        self.config: Optional[Dict[str, Any]] = None
        self.accounts: Dict[str, Dict[str, Any]] = {}   # account_id -> state
        self.ruleset: Optional[Dict[str, Any]] = None   # compiled
        self.ruleset_failed = False                     # SESSION_START compile failed

        # --- event bookkeeping ---
        self.history: List[Dict[str, Any]] = []        # processed, valid events
        self.answers: Dict[int, Dict[str, Any]] = {}   # seq -> stored response
        self.seen_payloads: Dict[int, str] = {}        # seq -> canonical payload
        self.processed_seqs: set = set()
        self.given_up_seqs: set = set()                # slot abandoned
        self.given_up_at: Dict[int, float] = {}        # seq -> monotonic time
        self.seen_events: Dict[int, Dict[str, Any]] = {}  # seq -> raw event
        self.next_seq: int = 1
        self.ended = False

        # --- fraud bookkeeping ---
        self.fraud_payees: Dict[str, bool] = {}
        self.beneficiary_adds: List[Dict[str, Any]] = []
        self.holds: Dict[int, Dict[str, Any]] = {}      # seq -> open hold record
        self.resolved_holds: set = set()

        # --- hold capacity ---
        self.hold_capacity_per_hour: int = 5
        self.holds_used_by_hour: Dict[int, int] = {}

        self.created_at = datetime.now()

    # ------------------------------------------------------------------
    # Ledger
    # ------------------------------------------------------------------

    def _account(self, account_id: str) -> Dict[str, Any]:
        acct = self.accounts.get(account_id)
        if acct is None:
            acct = {
                "account_id": account_id,
                "customer_id": None,
                "balance": 0,      # available balance
                "frozen": False,
            }
            self.accounts[account_id] = acct
        return acct

    def available_balance(self, account_id: str) -> int:
        acct = self.accounts.get(account_id)
        return acct["balance"] if acct else 0

    def credit(self, account_id: str, amount: int) -> None:
        acct = self._account(account_id)
        acct["balance"] += amount

    def debit(self, account_id: str, amount: int) -> None:
        acct = self._account(account_id)
        acct["balance"] -= amount

    def reserve(self, account_id: str, amount: int) -> None:
        acct = self._account(account_id)
        acct["balance"] -= amount

    def release(self, account_id: str, amount: int) -> None:
        acct = self._account(account_id)
        acct["balance"] += amount

    # ------------------------------------------------------------------
    # Rule evaluation
    # ------------------------------------------------------------------

    def _facts_read_by(self, ruleset: Dict[str, Any]) -> List[str]:
        """Every feature / built-in fact read by any enabled rule.

        Order: rule evaluation order, then the order facts appear within each
        rule's condition.  ``event.*`` paths are excluded: the spec says the
        facts dict must not echo event fields.
        """
        from .factmap import collect_facts  # local import to avoid cycles

        out: List[str] = []
        seen = set()
        for rule in ruleset["rules"]:
            for fact in collect_facts(rule["when"]):
                if fact in seen or fact.startswith("event."):
                    continue
                seen.add(fact)
                out.append(fact)
        return out

    def compute_facts(self, event: Dict[str, Any], now: datetime) -> Dict[str, Any]:
        """Compute the graded ``facts`` dict for an event.

        Only features and built-in facts (never ``event.*``) that an enabled
        rule reads are included.
        """
        if not self.ruleset:
            return {}

        wanted = self._facts_read_by(self.ruleset)
        if not wanted:
            return {}

        engine = FeatureEngine(self.history, self.accounts)
        balance_before = None
        if event.get("type") in MONEY_OUT_TYPES:
            balance_before = self.available_balance(event.get("account_id"))

        facts: Dict[str, Any] = {}
        for name in wanted:
            if name in FEATURES:
                value = engine.compute(name, event, now)
            elif name in BUILTIN_FACTS:
                value = engine.builtin(
                    name, event, now, balance_before,
                    self.fraud_payees, self.beneficiary_adds,
                )
            else:
                value = None
            facts[name] = value
        return facts

    def _evaluate(self, event: Dict[str, Any], now: datetime):
        """Run the rule engine.

        Returns ``(decision, reason_codes, matched_rules, facts)``.
        """
        ruleset = self.ruleset
        if not ruleset:
            # Failed SESSION_START: every event gets the default.
            default = {"decision": "APPROVE", "reason": "NONE"}
            return default["decision"], ["NONE"], [], {}

        facts = self.compute_facts(event, now)
        values = self._fact_values(event, now, facts)

        matched: List[str] = []
        reasons: List[str] = []
        best_decision = None

        for rule in ruleset["rules"]:
            ok = _eval_condition(rule["when"], values)
            if not ok:
                continue
            matched.append(rule["id"])
            rsn = rule["then"]["reason"]
            if rsn and rsn != "NONE" and rsn not in reasons:
                reasons.append(rsn)
            dec = rule["then"]["decision"]
            if best_decision is None or DECISION_SEVERITY[dec] > DECISION_SEVERITY[best_decision]:
                best_decision = dec
            if rule.get("stop"):
                break

        if best_decision is None:
            default = ruleset.get("default") or {"decision": "APPROVE", "reason": "NONE"}
            return default["decision"], ["NONE"], [], facts

        return best_decision, (reasons if reasons else ["NONE"]), matched, facts

    def _fact_values(self, event: Dict[str, Any], now: datetime,
                     facts: Dict[str, Any]) -> Dict[str, Any]:
        """Build the full value map used when evaluating conditions.

        Includes ``event.*`` paths (read from the raw event) plus the
        pre-computed feature / built-in values.
        """
        values: Dict[str, Any] = {}
        values.update(_event_facts(event))
        values.update(facts)
        # Built-in facts that no rule reads are still needed if a rule reads
        # them via event-style names; compute them on demand.
        return values

    # ------------------------------------------------------------------
    # Decision pipeline
    # ------------------------------------------------------------------

    def decide(self, event: Dict[str, Any]) -> Answer:
        """Run the decision pipeline for a money event (or ACK for others)."""
        etype = event.get("type")
        now = parse_ts(event["ts"])

        if etype in MONEY_IN_TYPES:
            account_id = event["account_id"]
            amount = event["amount"]
            self.credit(account_id, amount)
            body = {
                "decision": "APPROVE",
                "reason_codes": ["NONE"],
                "matched_rules": [],
                "actions": [],
                "balance_after": self.available_balance(account_id),
                "explanation": "Money in credited.",
            }
            return Answer(200, body)

        account_id = event["account_id"]
        amount = event["amount"]

        # Step 2: frozen account
        acct = self.accounts.get(account_id)
        if acct and acct["frozen"]:
            body = {
                "decision": "DECLINE",
                "reason_codes": ["ACCOUNT_FROZEN"],
                "matched_rules": [],
                "actions": [],
                "balance_after": self.available_balance(account_id),
                "explanation": "Account is frozen.",
            }
            return Answer(200, body)

        # Step 3: funds
        if self.available_balance(account_id) < amount:
            body = {
                "decision": "DECLINE",
                "reason_codes": ["INSUFFICIENT_FUNDS"],
                "matched_rules": [],
                "actions": [],
                "balance_after": self.available_balance(account_id),
                "explanation": "Insufficient available balance.",
            }
            return Answer(200, body)

        # Step 4: rule engine
        decision, reasons, matched, facts = self._evaluate(event, now)

        # Step 5: hold capacity
        if decision == "HOLD":
            hour = now.hour
            used = self.holds_used_by_hour.get(hour, 0)
            if used >= self.hold_capacity_per_hour:
                decision = "APPROVE"
                reasons = ["HOLD_CAPACITY_EXCEEDED"]
            else:
                self.holds_used_by_hour[hour] = used + 1

        # Step 6: freeze
        actions: List[Dict[str, Any]] = []
        if decision == "DECLINE":
            for rule in (self.ruleset or {}).get("rules", []):
                if rule["id"] in matched and rule["then"].get("freeze"):
                    actions.append({"type": "FREEZE", "account_id": account_id})
                    acct = self._account(account_id)
                    acct["frozen"] = True
                    break

        # Step 7: apply money effect
        if decision == "APPROVE":
            self.debit(account_id, amount)
            if etype == "TRANSFER":
                cp = event.get("counterparty") or {}
                cp_account = cp.get("account_id")
                if event.get("rail") == "INTERNAL" and cp_account:
                    self.credit(cp_account, amount)
        elif decision == "HOLD":
            self.reserve(account_id, amount)
            self.holds[event["seq"]] = {
                "seq": event["seq"],
                "account_id": account_id,
                "amount": amount,
                "type": etype,
                "event": event,
                "hour": now.hour,
                "open": True,
            }

        body = {
            "decision": decision,
            "reason_codes": reasons,
            "matched_rules": matched,
            "actions": actions,
            "balance_after": self.available_balance(account_id),
            "facts": facts,
            "explanation": _explain(decision, reasons, matched, facts),
        }
        return Answer(200, body)

    # ------------------------------------------------------------------
    # Analyst verdicts
    # ------------------------------------------------------------------

    def apply_verdict(self, event: Dict[str, Any]) -> None:
        ref = event.get("ref_seq")
        verdict = event.get("verdict")
        if not isinstance(ref, int) or verdict not in ("FRAUD", "LEGIT"):
            return

        # A FRAUD verdict on a TRANSFER marks the payee as a fraudster.
        if verdict == "FRAUD":
            src = self.seen_events.get(ref)
            if src and src.get("type") == "TRANSFER":
                cp = src.get("counterparty") or {}
                payee = cp.get("account_id")
                if payee:
                    self.fraud_payees[payee] = True

        hold = self.holds.get(ref)
        if hold is None or not hold["open"]:
            return
        hold["open"] = False
        self.resolved_holds.add(ref)

        account_id = hold["account_id"]
        amount = hold["amount"]

        if verdict == "FRAUD":
            # Release the reserved amount back to the sender.
            self.release(account_id, amount)
        else:
            # Capture: the money leaves the sender permanently.
            # The reservation already lowered the available balance, so the
            # debit is final; on an INTERNAL transfer credit the receiver.
            src = hold["event"]
            if src.get("type") == "TRANSFER" and src.get("rail") == "INTERNAL":
                cp = src.get("counterparty") or {}
                cp_account = cp.get("account_id")
                if cp_account:
                    self.credit(cp_account, amount)

    # ------------------------------------------------------------------
    # History helpers
    # ------------------------------------------------------------------


def _explain(decision, reasons, matched, facts) -> str:
    bits = []
    if matched:
        bits.append(f"{decision} by {', '.join(matched)}")
    else:
        bits.append(f"{decision} by default")
    if reasons and reasons != ["NONE"]:
        bits.append(f"reasons: {', '.join(reasons)}")
    if facts:
        bits.append(
            "facts: " + ", ".join(f"{k}={v}" for k, v in facts.items())
        )
    return "; ".join(bits) + "."


# ---------------------------------------------------------------------------
# Condition evaluation
# ---------------------------------------------------------------------------


def _eval_condition(cond: Dict[str, Any], values: Dict[str, Any]) -> bool:
    if "all" in cond:
        return all(_eval_condition(c, values) for c in cond["all"])
    if "any" in cond:
        return any(_eval_condition(c, values) for c in cond["any"])
    if "not" in cond:
        return not _eval_condition(cond["not"], values)
    return _eval_leaf(cond, values)


_MISSING = object()


def _eval_leaf(leaf: Dict[str, Any], values: Dict[str, Any]) -> bool:
    fact = leaf["fact"]
    op = leaf["op"]
    value = leaf.get("value")

    if op == "is_missing":
        actual = values.get(fact, _MISSING)
        return actual is _MISSING or actual is None

    actual = values.get(fact, _MISSING)
    if actual is _MISSING or actual is None:
        # Missing/null facts are false for every operator except is_missing.
        return False

    if op in ("gt", "gte", "lt", "lte"):
        if isinstance(actual, bool) or not isinstance(actual, (int, float)):
            return False
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return False
        if op == "gt":
            return actual > value
        if op == "gte":
            return actual >= value
        if op == "lt":
            return actual < value
        return actual <= value

    if op in ("eq", "neq"):
        if _same_type(actual, value):
            equal = actual == value
        else:
            equal = False
        return equal if op == "eq" else not equal

    if op in ("in", "not_in"):
        if not isinstance(value, list):
            value = [value]
        found = any(_same_type(actual, v) and actual == v for v in value)
        return found if op == "in" else not found

    if op == "contains_any":
        if not isinstance(actual, str):
            return False
        if not isinstance(value, list):
            value = [value]
        import unicodedata

        hay = unicodedata.normalize("NFC", actual).lower()
        for needle in value:
            if not isinstance(needle, str):
                continue
            nd = unicodedata.normalize("NFC", needle).lower()
            if nd in hay:
                return True
        return False

    return False


def _same_type(a: Any, b: Any) -> bool:
    """Strict JSON type equality (booleans are not numbers)."""
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    if isinstance(a, bool) and isinstance(b, bool):
        return True
    if isinstance(a, str) != isinstance(b, str):
        return False
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return True
    if a is None or b is None:
        return a is None and b is None
    return type(a) is type(b)


# ---------------------------------------------------------------------------
# event.* fact extraction
# ---------------------------------------------------------------------------

from .keywords import (
    BENEFICIARY_FIELDS,
    COUNTERPARTY_FIELDS,
    CUSTOMER_FIELDS,
    FLAT_EVENT_FIELDS,
    MERCHANT_FIELDS,
)


def _event_facts(event: Dict[str, Any]) -> Dict[str, Any]:
    """Map every ``event.<dotted path>`` to its value (or absent)."""
    out: Dict[str, Any] = {}
    for name, path in FLAT_EVENT_FIELDS.items():
        if name in event:
            out[path] = event[name]
    cust = event.get("customer")
    if isinstance(cust, dict):
        for name, path in CUSTOMER_FIELDS.items():
            if name in cust:
                out[path] = cust[name]
    cp = event.get("counterparty")
    if isinstance(cp, dict):
        for name, path in COUNTERPARTY_FIELDS.items():
            if name in cp:
                out[path] = cp[name]
    mer = event.get("merchant")
    if isinstance(mer, dict):
        for name, path in MERCHANT_FIELDS.items():
            if name in mer:
                out[path] = mer[name]
    ben = event.get("beneficiary")
    if isinstance(ben, dict):
        for name, path in BENEFICIARY_FIELDS.items():
            if name in ben:
                out[path] = ben[name]
    return out
