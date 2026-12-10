"""Keyword tables and phrase constants for the Night Watch rule language.

The rule language speaks a fixed English dialect.  Everything here is data:
the parser in ``compiler.py`` matches against these tables and nothing else.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Event field keywords -> dotted paths
# ---------------------------------------------------------------------------
# "event.customer.id" etc.  Mapped from the spoken phrases to fact names.
CUSTOMER_FIELDS = {
    "id": "event.customer.id",
    "segment": "event.customer.segment",
    "age_band": "event.customer.age_band",
    "account_age_days": "event.customer.account_age_days",
    "last_active_days": "event.customer.last_active_days",
    "avg_monthly_out": "event.customer.avg_monthly_out",
    "home_geo": "event.customer.home_geo",
}

COUNTERPARTY_FIELDS = {
    "account_id": "event.counterparty.account_id",
    "bank": "event.counterparty.bank",
    "name": "event.counterparty.name",
    "first_seen": "event.counterparty.first_seen",
}

MERCHANT_FIELDS = {
    "id": "event.merchant.id",
    "category": "event.merchant.category",
    "country": "event.merchant.country",
}

BENEFICIARY_FIELDS = {
    "account_id": "event.beneficiary.account_id",
    "bank": "event.beneficiary.bank",
    "name": "event.beneficiary.name",
}

# Flat event fields reachable as "event.<name>"
FLAT_EVENT_FIELDS = {
    "type": "event.type",
    "amount": "event.amount",
    "account_id": "event.account_id",
    "geo": "event.geo",
    "device_id": "event.device_id",
    "rail": "event.rail",
    "memo": "event.memo",
    "agent_id": "event.agent_id",
    "card_id": "event.card_id",
    "entry_mode": "event.entry_mode",
    "biller_category": "event.biller_category",
    "source": "event.source",
    "source_country": "event.source_country",
    "success": "event.success",
    "old_device_id": "event.old_device_id",
    "new_device_id": "event.new_device_id",
    "method": "event.method",
    "ref_seq": "event.ref_seq",
    "verdict": "event.verdict",
}

# Every event.<dotted path> the language may mention.
EVENT_FACTS = frozenset(
    set(FLAT_EVENT_FIELDS.values())
    | set(CUSTOMER_FIELDS.values())
    | set(COUNTERPARTY_FIELDS.values())
    | set(MERCHANT_FIELDS.values())
    | set(BENEFICIARY_FIELDS.values())
)

# ---------------------------------------------------------------------------
# Built-in facts
# ---------------------------------------------------------------------------
BUILTIN_FACTS = frozenset(
    {
        "account.balance",
        "txn.hour",
        "txn.geo_is_home",
        "txn.amount_pct_of_monthly_avg",
        "counterparty.is_new",
        "counterparty.first_seen_days",
        "counterparty.confirmed_fraud",
        "counterparty.mins_since_beneficiary_add",
    }
)

# ---------------------------------------------------------------------------
# Features  (f.<name>)
# ---------------------------------------------------------------------------
# Each entry: name -> spec.  The spec drives ``features.py``.
#
# kind:
#   "count"     -> number of matching past events
#   "sum"       -> sum of amounts
#   "max"       -> max amount (missing when empty)
#   "distinct"  -> number of distinct values of ``value_field``
#
# key:  which identity the past event must share with the current event
#   "account"   -> same account_id
#   "customer"  -> same customer.id
#   "card"      -> same card_id
#   "device"    -> same device_id
#   "payee"     -> same counterparty.account_id
#
# types:  event types that qualify
# window: minutes, inclusive both ends
# cur:   whether the current event itself counts
# value_field: for distinct / sum / max

FEATURES = {
    # ---- MFS cash-out ----
    "f.agents_90m": dict(
        kind="distinct", types=("MFS_CASHOUT",), key="account",
        value_field="agent_id", window=90, cur=True,
    ),
    "f.cash_count_60m": dict(
        kind="count", types=("MFS_CASHOUT",), key="customer", window=60, cur=False,
    ),
    "f.cash_max_45m": dict(
        kind="max", types=("MFS_CASHOUT",), key="account", window=45, cur=False,
    ),
    "f.cashouts_10m": dict(
        kind="count", types=("MFS_CASHOUT",), key="account", window=10, cur=False,
    ),
    # ---- Bill pay ----
    "f.bills_20m": dict(
        kind="count", types=("BILL_PAY",), key="account", window=20, cur=False,
    ),
    # ---- Card ----
    "f.card_30m": dict(
        kind="count", types=("CARD_TXN",), key="card", window=30, cur=False,
    ),
    "f.card_cnt_5m": dict(
        kind="count", types=("CARD_TXN",), key="card", window=5, cur=False,
    ),
    "f.card_count_10m": dict(
        kind="count", types=("CARD_TXN",), key="card", window=10, cur=False,
    ),
    "f.card_txn_15m": dict(
        kind="count", types=("CARD_TXN",), key="card", window=15, cur=False,
    ),
    "f.card_max_120m": dict(
        kind="max", types=("CARD_TXN",), key="card", window=120, cur=True,
    ),
    "f.card_max_30m": dict(
        kind="max", types=("CARD_TXN",), key="card", window=30, cur=False,
    ),
    "f.small_card_10m": dict(
        kind="count", types=("CARD_TXN",), key="card", window=10, cur=False,
        amount_max=100,
    ),
    # ---- Counterparty / payee fan-in ----
    "f.cp_senders_30m": dict(
        kind="distinct", types=("TRANSFER",), key="payee",
        value_field="account_id", window=30, cur=True,
    ),
    "f.payers_60m": dict(
        kind="distinct", types=("TRANSFER",), key="payee",
        value_field="account_id", window=60, cur=False,
    ),
    "f.senders_15m": dict(
        kind="distinct", types=("TRANSFER",), key="payee",
        value_field="account_id", window=15, cur=True,
    ),
    "f.senders_to_cp_60m": dict(
        kind="distinct", types=("TRANSFER",), key="payee",
        value_field="account_id", window=60, cur=True,
    ),
    # ---- Customer level ----
    "f.cust_amt_60m": dict(
        kind="sum", types=("TRANSFER", "LOGIN"), key="customer", window=60, cur=False,
    ),
    "f.devices_60m": dict(
        kind="distinct", types=("LOGIN",), key="customer",
        value_field="device_id", window=60, cur=False,
    ),
    "f.failed_25m": dict(
        kind="count", types=("LOGIN",), key="customer", window=25, cur=False,
        success=False,
    ),
    "f.failed_logins_20m": dict(
        kind="count", types=("LOGIN",), key="customer", window=20, cur=False,
        success=False,
    ),
    "f.failed_logins_30m": dict(
        kind="count", types=("LOGIN",), key="customer", window=30, cur=False,
        success=False,
    ),
    "f.failed_logins_45m": dict(
        kind="count", types=("LOGIN",), key="customer", window=45, cur=False,
        success=False,
    ),
    "f.failed_logins_60m": dict(
        kind="count", types=("LOGIN",), key="customer", window=60, cur=False,
        success=False,
    ),
    # ---- Device level ----
    "f.dev_big_60m": dict(
        kind="count", types=("TRANSFER", "MFS_CASHOUT"), key="device",
        window=60, cur=False, amount_min=10000,
    ),
    "f.dev_fail_30m": dict(
        kind="count", types=("LOGIN",), key="device", window=30, cur=False,
        success=False,
    ),
    "f.dev_people_60m": dict(
        kind="distinct", types=("LOGIN", "TRANSFER"), key="device",
        value_field="customer_id", window=60, cur=False,
    ),
    # ---- Memos ----
    "f.last_memo": dict(
        kind="latest", types=("TRANSFER",), key="account", window=None, cur=False,
        value_field="memo",
    ),
    "f.last_out_memo": dict(
        kind="latest", types=("TRANSFER", "MFS_CASHOUT"), key="account",
        window=None, cur=False, value_field="memo",
    ),
    # ---- Time-since features ----
    "f.last_reset_method": dict(
        kind="latest", types=("PASSWORD_RESET",), key="customer", window=None,
        cur=False, value_field="method",
    ),
    "f.new_device": dict(
        kind="latest", types=("DEVICE_CHANGE",), key="customer", window=None,
        cur=False, value_field="new_device_id",
    ),
    "f.mins_since_device_change": dict(
        kind="mins_since", types=("DEVICE_CHANGE",), key="customer", window=None,
        cur=False,
    ),
    "f.mins_since_fail": dict(
        kind="mins_since", types=("LOGIN",), key="customer", window=None,
        cur=False, success=False,
    ),
    "f.mins_since_login": dict(
        kind="mins_since", types=("LOGIN",), key="customer", window=None,
        cur=False, success=True,
    ),
    "f.mins_since_out": dict(
        kind="mins_since", types=("OUT",), key="account", window=None, cur=False,
    ),
    "f.mins_since_reset": dict(
        kind="mins_since", types=("PASSWORD_RESET",), key="customer", window=None,
        cur=False,
    ),
    "f.mins_since_sim_swap": dict(
        kind="mins_since", types=("SIM_SWAP",), key="customer", window=None,
        cur=False,
    ),
    # ---- Outgoing totals ----
    "f.out_cnt_60m": dict(
        kind="count", types=("OUT",), key="account", window=60, cur=False,
    ),
    "f.out_count_10m": dict(
        kind="count", types=("OUT",), key="account", window=10, cur=False,
    ),
    "f.out_count_15m": dict(
        kind="count", types=("OUT",), key="account", window=15, cur=False,
    ),
    "f.out_count_20m": dict(
        kind="count", types=("OUT",), key="account", window=20, cur=False,
    ),
    "f.out_count_25m": dict(
        kind="count", types=("OUT",), key="account", window=25, cur=False,
    ),
    "f.out_count_30m": dict(
        kind="count", types=("OUT",), key="account", window=30, cur=False,
    ),
    "f.out_new_sum_90m": dict(
        kind="sum", types=("TRANSFER",), key="account", window=90, cur=False,
        require_new_counterparty=True,
    ),
    "f.out_sum_15m": dict(
        kind="sum", types=("OUT",), key="account", window=15, cur=False,
    ),
    "f.out_sum_30m": dict(
        kind="sum", types=("OUT",), key="account", window=30, cur=False,
    ),
    "f.out_sum_60m": dict(
        kind="sum", types=("OUT",), key="account", window=60, cur=False,
    ),
    "f.out_sum_90m": dict(
        kind="sum", types=("OUT",), key="account", window=90, cur=False,
    ),
    "f.out_sum_30m_inc": dict(
        kind="sum", types=("OUT",), key="account", window=30, cur=True,
    ),
    "f.tr_max_60m": dict(
        kind="max", types=("TRANSFER",), key="account", window=60, cur=False,
    ),
}

# Feature families that only exist for a specific window, used by the parser
# when it has to guess which concrete keyword a phrase refers to.
FEATURE_BY_NAME = FEATURES

ALL_FACTS = EVENT_FACTS | BUILTIN_FACTS | frozenset(FEATURES.keys())

# Facts whose value is a JSON boolean.
BOOLEAN_FACTS = frozenset(
    {
        "txn.geo_is_home",
        "counterparty.is_new",
        "counterparty.confirmed_fraud",
        "event.success",
    }
)

# ---------------------------------------------------------------------------
# Decisions / reasons
# ---------------------------------------------------------------------------
DECISIONS = ("APPROVE", "HOLD", "DECLINE")

FRAUD_REASONS = (
    "ACCOUNT_TAKEOVER",
    "MULE_ACTIVITY",
    "SOCIAL_ENGINEERING_SCAM",
    "CARD_TESTING",
    "DORMANT_REACTIVATION",
    "NONE",
)

DECISION_SEVERITY = {"APPROVE": 0, "HOLD": 1, "DECLINE": 2}

# Event types
EVENT_TYPES = frozenset(
    {
        "SESSION_START",
        "SESSION_END",
        "RULES_UPDATE",
        "LOGIN",
        "SIM_SWAP",
        "DEVICE_CHANGE",
        "PASSWORD_RESET",
        "BENEFICIARY_ADD",
        "TRANSFER",
        "MFS_CASHOUT",
        "CARD_TXN",
        "BILL_PAY",
        "SALARY_CREDIT",
        "REMITTANCE_IN",
        "ANALYST_VERDICT",
    }
)

MONEY_OUT_TYPES = frozenset({"TRANSFER", "MFS_CASHOUT", "CARD_TXN", "BILL_PAY"})
MONEY_IN_TYPES = frozenset({"SALARY_CREDIT", "REMITTANCE_IN"})
MONEY_TYPES = MONEY_OUT_TYPES | MONEY_IN_TYPES
OUT_TYPES = MONEY_OUT_TYPES

RAILS = frozenset({"NPSB", "BEFTN", "RTGS", "INTERNAL"})
ENTRY_MODES = frozenset({"ONLINE", "POS"})
SEGMENTS = frozenset(
    {"STUDENT", "SALARIED", "BUSINESS", "ELDERLY", "EXPAT_FAMILY", "GENERAL"}
)
AGE_BANDS = frozenset({"18-25", "26-35", "36-45", "46-59", "60+"})
VERDICTS = frozenset({"FRAUD", "LEGIT"})
