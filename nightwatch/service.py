"""The Night Watch service: session orchestration, ordering and HTTP surface.

Ordering model
--------------
Every night has one *sequencer* coroutine.  Incoming events for a session are
placed into ``pending`` and the sequencer consumes them strictly in ``seq``
order.  A request waits on a future keyed by its ``seq`` and is resolved with
that event's answer.

When the sequencer wants seq N but N has not arrived, it waits at most
``gap_timeout_ms`` (1500 ms by default).  If N arrives in time it is consumed
immediately; otherwise N's slot is *given up* and the sequencer moves on to
the next available seq.  A copy of N that arrives after the slot was given up
gets 409 STALE_SEQ.
"""

from __future__ import annotations

import asyncio
import json
import time
from typing import Any, Dict, Optional, Tuple

from .compiler import compile_ruleset
from .keywords import MONEY_IN_TYPES, MONEY_OUT_TYPES
from .session import ACK_BODY, Answer, Session
from .validation import ValidationError, validate_event

__all__ = ["NightWatchService", "Store"]

DEFAULT_GAP_TIMEOUT_MS = 1500


def _canonical(event: Dict[str, Any]) -> str:
    """Canonical JSON of an event for duplicate detection.

    ``received_at`` is excluded: it is network arrival time and carries no
    meaning for the pipeline.
    """
    stripped = {k: v for k, v in event.items() if k != "received_at"}
    return json.dumps(stripped, sort_keys=True, ensure_ascii=False, default=str)


class Store:
    """Keeps sessions, one per night."""

    def __init__(self) -> None:
        self.sessions: Dict[str, Session] = {}

    def get(self, session_id: str) -> Optional[Session]:
        return self.sessions.get(session_id)

    def create(self, session_id: str) -> Session:
        sess = Session(session_id)
        self.sessions[session_id] = sess
        return sess


class NightWatchService:
    """Applies the API contract to incoming events."""

    def __init__(self) -> None:
        self.store = Store()
        # session_id -> runtime ordering state
        self._rt: Dict[str, "_Runtime"] = {}

    # ------------------------------------------------------------------
    # Entry point
    # ------------------------------------------------------------------

    async def handle(self, raw_body: bytes) -> Answer:
        """Handle one POST /decide request body."""
        try:
            event = json.loads(raw_body.decode("utf-8"))
        except Exception:
            return Answer(400, {"error": "MALFORMED_JSON"})
        if not isinstance(event, dict):
            return Answer(400, {"error": "MALFORMED_JSON"})

        try:
            event, etype = validate_event(event)
        except ValidationError as exc:
            return Answer(exc.status, {"error": exc.code})

        session_id = event["session_id"]
        seq = event["seq"]

        sess = self.store.get(session_id)
        if sess is None:
            if etype == "SESSION_START":
                sess = self.store.create(session_id)
            else:
                return Answer(400, {"error": "UNKNOWN_SESSION"})

        rt = self._rt.get(session_id)
        if rt is None:
            rt = _Runtime(session_id)
            self._rt[session_id] = rt

        # ---- duplicate / mismatch / stale ----------------------------------
        async with rt.gate:
            stored = sess.seen_payloads.get(seq)
            if stored is not None:
                if stored == _canonical(event):
                    prior = sess.answers.get(seq)
                    if prior is not None:
                        return Answer(prior["status"], prior["body"])
                    return Answer(422, {"error": "COMPILATION_FAILED"})
                return Answer(409, {"error": "PAYLOAD_MISMATCH"})

            if seq in sess.given_up_seqs:
                return Answer(409, {"error": "STALE_SEQ"})

            if seq < rt.next_seq and seq not in sess.seen_payloads:
                # The night already moved past this slot without it.
                return Answer(409, {"error": "STALE_SEQ"})

            # ---- enqueue --------------------------------------------------
            future: asyncio.Future = rt.loop.create_future()
            rt.pending[seq] = (event, etype, future)
            rt.wakeup.set()
            if rt.task is None or rt.task.done():
                rt.task = rt.loop.create_task(self._sequencer(rt, sess))

        # ---- wait for this seq's answer ------------------------------------
        status, body = await future
        return Answer(status, body)

    # ------------------------------------------------------------------
    # Sequencer
    # ------------------------------------------------------------------

    async def _sequencer(self, rt: "_Runtime", sess: Session) -> None:
        """Consume pending events strictly in seq order."""
        try:
            while True:
                async with rt.gate:
                    if not rt.pending:
                        # Nothing left to do.  Clearing the task reference and
                        # re-checking the buffer under the same lock keeps a
                        # newly arriving event from finding a finished task.
                        rt.task = None
                        if not rt.pending:
                            return
                        continue
                    target = rt.next_seq
                    entry = rt.pending.get(target)

                if entry is None:
                    # A gap: wait for the missing seq, but never forever.
                    timeout_ms = DEFAULT_GAP_TIMEOUT_MS
                    if sess.config:
                        timeout_ms = sess.config.get(
                            "gap_timeout_ms", DEFAULT_GAP_TIMEOUT_MS
                        )
                    arrived = await self._await_seq(rt, target, timeout_ms / 1000.0)
                    if not arrived:
                        async with rt.gate:
                            # Give the slot up and move on.
                            sess.given_up_seqs.add(target)
                            sess.given_up_at[target] = time.monotonic()
                            rt.next_seq = target + 1
                        continue

                async with rt.gate:
                    entry = rt.pending.get(target)
                    if entry is None:
                        rt.next_seq = target + 1
                        continue
                    event, etype, future = rt.pending.pop(target)
                    rt.next_seq = target + 1

                status, body = self._evaluate(sess, event, etype)
                sess.seen_payloads[target] = _canonical(event)
                sess.answers[target] = {"status": status, "body": body}
                if not future.done():
                    future.set_result((status, body))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # pragma: no cover - defensive
            for _seq, (_ev, _ty, fut) in list(rt.pending.items()):
                if not fut.done():
                    fut.set_exception(exc)
            rt.pending.clear()
            rt.task = None

    async def _await_seq(self, rt: "_Runtime", target: int, timeout: float) -> bool:
        """Wait until seq ``target`` arrives (or the timeout elapses).

        Must be called *without* holding ``rt.gate``.
        """
        deadline = time.monotonic() + timeout
        while True:
            async with rt.gate:
                if target in rt.pending:
                    return True
                if rt.next_seq > target:
                    return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            rt.wakeup.clear()
            try:
                await asyncio.wait_for(rt.wakeup.wait(), timeout=remaining)
            except asyncio.TimeoutError:
                return False

    # ------------------------------------------------------------------
    # Event evaluation (runs on the sequencer)
    # ------------------------------------------------------------------

    def _evaluate(self, sess: Session, event: Dict[str, Any], etype: str) -> Tuple[int, Any]:
        """Run the pipeline for one event; returns ``(status, body)``."""

        if etype == "SESSION_START":
            self._init_session(sess, event)
            self._record(sess, event)
            if sess.ruleset_failed:
                # The night still exists (config, accounts) but has no rules.
                # The event takes its seq's turn, and a duplicate repeats 422.
                return 422, {"error": "COMPILATION_FAILED"}
            return 200, dict(ACK_BODY)

        if etype == "RULES_UPDATE":
            try:
                compiled = compile_ruleset(event["rules"])
            except Exception:
                # The previous ruleset stays in force; the event still takes
                # its seq's turn and a duplicate repeats the 422.
                return 422, {"error": "COMPILATION_FAILED"}
            sess.ruleset = compiled
            sess.ruleset_failed = False
            return 200, dict(ACK_BODY)

        if etype == "ANALYST_VERDICT":
            sess.apply_verdict(event)
            self._record(sess, event)
            return 200, dict(ACK_BODY)

        if etype == "BENEFICIARY_ADD":
            sess.beneficiary_adds.append(event)

        if etype in MONEY_OUT_TYPES or etype in MONEY_IN_TYPES:
            problem = self._check_account(sess, event, etype)
            if problem is not None:
                return problem
            answer = sess.decide(event)
            self._record(sess, event)
            return answer.status, answer.body

        self._record(sess, event)
        return 200, dict(ACK_BODY)

    def _check_account(self, sess: Session, event: Dict[str, Any], etype: str):
        """Return an error tuple when the account is unknown."""
        account_id = event.get("account_id")
        if account_id not in sess.accounts:
            return 400, {"error": "UNKNOWN_ACCOUNT"}
        if etype == "TRANSFER" and event.get("rail") == "INTERNAL":
            cp = event.get("counterparty") or {}
            cp_account = cp.get("account_id")
            if cp_account not in sess.accounts:
                return 400, {"error": "UNKNOWN_ACCOUNT"}
        return None

    def _record(self, sess: Session, event: Dict[str, Any]) -> None:
        """Append a processed event to the night's history."""
        sess.history.append({"event": event})
        sess.seen_events[event["seq"]] = event
        sess.processed_seqs.add(event["seq"])

    def _init_session(self, sess: Session, event: Dict[str, Any]) -> None:
        config = event["config"]
        sess.config = config
        sess.hold_capacity_per_hour = config.get("hold_capacity_per_hour", 5)
        for acct in config.get("accounts") or []:
            sess.accounts[acct["account_id"]] = {
                "account_id": acct["account_id"],
                "customer_id": acct.get("customer_id"),
                "balance": acct.get("balance", 0),
                "frozen": False,
            }
        try:
            sess.ruleset = compile_ruleset(config.get("rules") or {})
            sess.ruleset_failed = False
        except Exception:
            sess.ruleset = None
            sess.ruleset_failed = True


class _Runtime:
    """Per-session ordering runtime."""

    def __init__(self, session_id: str):
        self.session_id = session_id
        self.loop = asyncio.get_event_loop()
        self.gate = asyncio.Lock()
        self.wakeup = asyncio.Event()
        self.pending: Dict[int, Tuple[Dict[str, Any], str, asyncio.Future]] = {}
        self.next_seq: int = 1
        self.task: Optional[asyncio.Task] = None
