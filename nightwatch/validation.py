"""Event validation.

Each invalid test event has exactly one problem, so validation stops at the
first problem found and reports it as ``(status, code)``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from .keywords import (
    AGE_BANDS,
    ENTRY_MODES,
    EVENT_TYPES,
    RAILS,
    SEGMENTS,
    VERDICTS,
)

__all__ = ["validate_event", "ValidationError"]


class ValidationError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


def _err(code: str) -> ValidationError:
    status = 400 if code != "UNKNOWN_SESSION" else 400
    return ValidationError(status, code)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_nonempty_str(value: Any) -> bool:
    return isinstance(value, str) and value != ""


def _require(event: Dict[str, Any], key: str) -> Any:
    if key not in event or event[key] is None:
        raise _err("MISSING_FIELD")
    return event[key]


def _require_int(event: Dict[str, Any], key: str) -> int:
    value = _require(event, key)
    if not _is_int(value):
        raise _err("INVALID_FIELD")
    return value


def _require_str(event: Dict[str, Any], key: str) -> str:
    value = _require(event, key)
    if not isinstance(value, str):
        raise _err("INVALID_FIELD")
    return value


def _require_bool(event: Dict[str, Any], key: str) -> bool:
    value = _require(event, key)
    if not isinstance(value, bool):
        raise _err("INVALID_FIELD")
    return value


def _require_dict(event: Dict[str, Any], key: str) -> Dict[str, Any]:
    value = _require(event, key)
    if not isinstance(value, dict):
        raise _err("INVALID_FIELD")
    return value


def _valid_ts(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _check_customer(block: Any) -> None:
    if not isinstance(block, dict):
        raise _err("INVALID_FIELD")
    for key in ("id", "segment", "age_band", "home_geo"):
        if key not in block or block[key] is None:
            raise _err("MISSING_FIELD")
    for key in ("account_age_days", "last_active_days", "avg_monthly_out"):
        if key not in block or block[key] is None:
            raise _err("MISSING_FIELD")
        if not _is_int(block[key]):
            raise _err("INVALID_FIELD")
    if block["account_age_days"] < 0 or block["last_active_days"] < 0:
        raise _err("INVALID_FIELD")
    if block["avg_monthly_out"] < 0:
        raise _err("INVALID_FIELD")
    if not _is_nonempty_str(block["id"]):
        raise _err("INVALID_FIELD")
    if block["segment"] not in SEGMENTS:
        raise _err("INVALID_FIELD")
    if block["age_band"] not in AGE_BANDS:
        raise _err("INVALID_FIELD")
    if not isinstance(block["home_geo"], str):
        raise _err("INVALID_FIELD")


def _check_counterparty(block: Any) -> None:
    if not isinstance(block, dict):
        raise _err("INVALID_FIELD")
    for key in ("account_id", "bank", "name"):
        if key not in block or block[key] is None:
            raise _err("MISSING_FIELD")
        if not isinstance(block[key], str):
            raise _err("INVALID_FIELD")
    # "first_seen" is required as a key; its value may be null.
    if "first_seen" not in block:
        raise _err("MISSING_FIELD")
    fs = block["first_seen"]
    if fs is not None:
        if not isinstance(fs, str):
            raise _err("INVALID_FIELD")
        try:
            datetime.fromisoformat(fs)
        except ValueError:
            raise _err("INVALID_FIELD")


def _check_merchant(block: Any) -> None:
    if not isinstance(block, dict):
        raise _err("INVALID_FIELD")
    for key in ("id", "category", "country"):
        if key not in block or block[key] is None:
            raise _err("MISSING_FIELD")
        if not isinstance(block[key], str):
            raise _err("INVALID_FIELD")


def _check_beneficiary(block: Any) -> None:
    if not isinstance(block, dict):
        raise _err("INVALID_FIELD")
    for key in ("account_id", "bank", "name"):
        if key not in block or block[key] is None:
            raise _err("MISSING_FIELD")
        if not isinstance(block[key], str):
            raise _err("INVALID_FIELD")


def _check_amount(event: Dict[str, Any]) -> int:
    amount = _require(event, "amount")
    if not _is_int(amount):
        raise _err("INVALID_FIELD")
    if amount <= 0:
        raise _err("INVALID_FIELD")
    return amount


def _check_config(config: Any) -> None:
    if not isinstance(config, dict):
        raise _err("INVALID_FIELD")
    for key in ("night_start", "night_end", "hold_capacity_per_hour",
                "gap_timeout_ms", "accounts", "rules"):
        if key not in config or config[key] is None:
            raise _err("MISSING_FIELD")
    if not _valid_ts(config["night_start"]):
        raise _err("INVALID_FIELD")
    if not _valid_ts(config["night_end"]):
        raise _err("INVALID_FIELD")
    if not _is_int(config["hold_capacity_per_hour"]) or config["hold_capacity_per_hour"] < 0:
        raise _err("INVALID_FIELD")
    if not _is_int(config["gap_timeout_ms"]) or config["gap_timeout_ms"] < 0:
        raise _err("INVALID_FIELD")
    accounts = config["accounts"]
    if not isinstance(accounts, list):
        raise _err("INVALID_FIELD")
    for acct in accounts:
        if not isinstance(acct, dict):
            raise _err("INVALID_FIELD")
        for key in ("account_id", "customer_id", "balance"):
            if key not in acct or acct[key] is None:
                raise _err("MISSING_FIELD")
        if not isinstance(acct["account_id"], str) or not isinstance(acct["customer_id"], str):
            raise _err("INVALID_FIELD")
        if not _is_int(acct["balance"]):
            raise _err("INVALID_FIELD")
    if not isinstance(config["rules"], dict):
        raise _err("INVALID_FIELD")


def validate_event(event: Any) -> Tuple[Dict[str, Any], str]:
    """Validate a decoded event.

    Returns ``(event, type)``.  Raises ``ValidationError`` with the HTTP
    status and error code on the first problem found.
    """
    if not isinstance(event, dict):
        raise _err("MALFORMED_JSON")

    etype = event.get("type")
    if etype is None:
        raise _err("MISSING_FIELD")
    if not isinstance(etype, str):
        raise _err("INVALID_FIELD")
    if etype not in EVENT_TYPES:
        raise _err("UNKNOWN_TYPE")

    # Envelope
    if "session_id" not in event or event["session_id"] is None:
        raise _err("MISSING_FIELD")
    if not isinstance(event["session_id"], str):
        raise _err("INVALID_FIELD")
    if "seq" not in event or event["seq"] is None:
        raise _err("MISSING_FIELD")
    if not _is_int(event["seq"]) or event["seq"] < 1:
        raise _err("INVALID_FIELD")
    if "ts" not in event or event["ts"] is None:
        raise _err("MISSING_FIELD")
    if not _valid_ts(event["ts"]):
        raise _err("INVALID_FIELD")

    # Type-specific fields
    if etype == "SESSION_START":
        _check_config(_require(event, "config"))
    elif etype == "SESSION_END":
        pass
    elif etype == "RULES_UPDATE":
        rules = _require(event, "rules")
        if not isinstance(rules, dict):
            raise _err("INVALID_FIELD")
    elif etype == "LOGIN":
        _check_customer(_require(event, "customer"))
        _require_str(event, "device_id")
        _require_str(event, "geo")
        _require_bool(event, "success")
    elif etype == "SIM_SWAP":
        _check_customer(_require(event, "customer"))
    elif etype == "DEVICE_CHANGE":
        _check_customer(_require(event, "customer"))
        _require_str(event, "old_device_id")
        _require_str(event, "new_device_id")
    elif etype == "PASSWORD_RESET":
        _check_customer(_require(event, "customer"))
        _require_str(event, "device_id")
        _require_str(event, "method")
    elif etype == "BENEFICIARY_ADD":
        _check_customer(_require(event, "customer"))
        _check_beneficiary(_require(event, "beneficiary"))
    elif etype == "TRANSFER":
        _check_customer(_require(event, "customer"))
        _require_str(event, "account_id")
        _check_amount(event)
        rail = _require_str(event, "rail")
        if rail not in RAILS:
            raise _err("INVALID_FIELD")
        _require_str(event, "device_id")
        _require_str(event, "geo")
        _check_counterparty(_require(event, "counterparty"))
    elif etype == "MFS_CASHOUT":
        _check_customer(_require(event, "customer"))
        _require_str(event, "account_id")
        _check_amount(event)
        _require_str(event, "agent_id")
        _require_str(event, "geo")
    elif etype == "CARD_TXN":
        _check_customer(_require(event, "customer"))
        _require_str(event, "account_id")
        _check_amount(event)
        _require_str(event, "card_id")
        _check_merchant(_require(event, "merchant"))
        entry = _require_str(event, "entry_mode")
        if entry not in ENTRY_MODES:
            raise _err("INVALID_FIELD")
    elif etype == "BILL_PAY":
        _check_customer(_require(event, "customer"))
        _require_str(event, "account_id")
        _check_amount(event)
        _require_str(event, "biller_category")
    elif etype == "SALARY_CREDIT":
        _check_customer(_require(event, "customer"))
        _require_str(event, "account_id")
        _check_amount(event)
        _require_str(event, "source")
    elif etype == "REMITTANCE_IN":
        _check_customer(_require(event, "customer"))
        _require_str(event, "account_id")
        _check_amount(event)
        _require_str(event, "source_country")
    elif etype == "ANALYST_VERDICT":
        ref = _require_int(event, "ref_seq")
        if ref < 1:
            raise _err("INVALID_FIELD")
        verdict = _require_str(event, "verdict")
        if verdict not in VERDICTS:
            raise _err("INVALID_FIELD")

    return event, etype
