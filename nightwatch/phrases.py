"""English fact phrases.

Each fact the rule language can mention has one or more canonical English
sayings.  The compiler scans a condition clause for these phrases and maps
them onto the fact keyword table (``keywords.py``).

Patterns are regular expressions applied case-insensitively.  Longer /
more specific patterns are tried first so that, e.g., "never paid this payee
before" wins over a generic "before".
"""

from __future__ import annotations

import re
from typing import List, Tuple

# (regex, fact keyword)
FACT_PATTERNS: List[Tuple[str, str]] = []


def _p(pattern: str, fact: str) -> None:
    FACT_PATTERNS.append((pattern, fact))


# ---------------------------------------------------------------------------
# Outgoing-payment family: transfers, MFS cash-outs, card payments, bill payments
# ---------------------------------------------------------------------------
_OUT_KINDS = (
    r"(?:outgoing\s+(?:payments?|transactions?)\s*"
    r"\(\s*(?:a\s+)?transfer[s]?,?\s*MFS\s+cash[-\s]?outs?,\s*card\s+payments?\s*"
    r"(?:or|and)\s*bill\s+payments?\s*\)"
    r"|outgoing\s+payments?\s*\(\s*transfers?,\s*MFS\s+cash[-\s]?outs?,\s*"
    r"card\s+payments?\s*or\s+bill\s+payments?\s*\)"
    r"|outgoing\s+(?:payments?|transactions?)"
    r"|outward\s+(?:payments?|transactions?)"
    r"|out(?:going)?\s+money\s+sent"
    r"|outbound\s+(?:payments?|transactions?)"
    r"|(?:a\s+)?(?:transfer[s]?|MFS\s+cash[-\s]?outs?|card\s+payments?|bill\s+payments?)\s+"
    r"(?:made\s+)?from\s+the\s+same\s+account"
    r"|payments?\s+made\s+from\s+the\s+same\s+account"
    r"|outgoing\s+payments?\s+from\s+the\s+same\s+account"
    r"|out\s+transactions?\s+from\s+the\s+same\s+account"
    r"|outbound\s+payments?\s+from\s+the\s+same\s+account"
    r"|money\s+sent\s+out\s+from\s+the\s+same\s+account"
    r"|out\s+payments?\s+on\s+the\s+same\s+account"
    r"|outgoing\s+activity\s+on\s+the\s+same\s+account"
    r"|outgoing\s+payments?\s+on\s+the\s+same\s+account"
    r"|outgoing\s+payments?\s+on\s+this\s+account"
    r"|outgoing\s+payments?\s+from\s+this\s+account"
    r"|outgoing\s+payments?\s+from\s+the\s+account"
    r"|the\s+account\s+(?:has|had)\s+already\s+sent"
    r"|the\s+account\s+already\s+(?:made|sent|has\s+sent)"
    r"|the\s+same\s+account\s+(?:has\s+already\s+)?sent"
    r"|already\s+sent\s+.*?\s+from\s+(?:the|this)\s+(?:same\s+)?account"
    r"|outgoing\s+payments?"
    r"|out\s+payments?"
    r"|outbound\s+payments?"
    r"|money\s+sent\s+out"
    r"|outgoing\s+transactions?"
    r"|out\s+transactions?"
    r"|outbound\s+transactions?"
    r"|payments?\s+out\s+of\s+the\s+account"
    r"|outgoing\s+volume"
    r"|sent\s+money\s+out"
    r"|spent\s+money\s+out"
    r"|debited?\s+for\s+outgoing\s+payments?"
    r"|outgoing\s+debits?"
    r"|money\s+leaving\s+the\s+account"
    r"|money\s+that\s+left\s+the\s+account"
    r"|outward\s+payments?"
    r"|out\s+flow"
    r"|outflow"
    r"|outward\s+flow"
    r"|outward\s+transactions?"
    r"|out\s+activity"
    r"|outgoing\s+activity"
    r"|outbound\s+activity"
    r"|out\s+money"
    r"|outgoing\s+funds"
    r"|outbound\s+funds"
    r"|spending\s+on\s+outgoing\s+payments?"
    r"|the\s+account\s+(?:has\s+)?(?:made|sent)\s+\d+"
    r"|number\s+of\s+outgoing\s+payments?"
    r"|count\s+of\s+outgoing\s+payments?"
    r"|total\s+of\s+outgoing\s+payments?"
    r"|number\s+of\s+out\s+payments?"
    r"|count\s+of\s+out\s+payments?"
    r"|number\s+of\s+outgoing\s+transactions?"
    r"|count\s+of\s+outgoing\s+transactions?"
    r")"
)

# ---------------------------------------------------------------------------
# Generic patterns
# ---------------------------------------------------------------------------

# Counterparty newness
_p(
    r"(?:a\s+)?transfer\s+to\s+a?\s*payee\s+(?:they|the\s+customer|this\s+customer|"
    r"he|she|this\s+account|the\s+account)\s+(?:has\s+never|have\s+never|had\s+never)"
    r"\s+(?:paid|transferred\s+to|transferred\s+money\s+to|sent\s+money\s+to|"
    r"sent\s+payments?\s+to|transferred\s+to)\s+(?:this\s+)?(?:payee|them|him|her|"
    r"them\s+before)?\s*(?:before)?",
    "counterparty.is_new",
)
_p(
    r"(?:a\s+)?transfer\s+to\s+a?\s*payee\s+(?:they|the\s+customer|this\s+customer|"
    r"he|she|this\s+account|the\s+account)\s+(?:has\s+)?never\s+"
    r"(?:paid|transferred\s+to|sent\s+money\s+to|transferred\s+to)\s+"
    r"(?:this\s+)?(?:payee|them|him|her)?\s*(?:before)?",
    "counterparty.is_new",
)
_p(
    r"(?:the\s+)?payee\s+(?:is|was)\s+new\b",
    "counterparty.is_new",
)
_p(
    r"(?:the\s+)?counterparty\s+(?:is|was)\s+new\b",
    "counterparty.is_new",
)
_p(
    r"a\s+(?:new|brand[-\s]?new)\s+payee",
    "counterparty.is_new",
)
_p(
    r"a\s+(?:new|brand[-\s]?new)\s+counterparty",
    "counterparty.is_new",
)
_p(
    r"a\s+(?:new|brand[-\s]?new)\s+payee\s+account",
    "counterparty.is_new",
)
_p(
    r"never\s+paid\s+(?:this|that)\s+payee\s+before",
    "counterparty.is_new",
)
_p(
    r"never\s+paid\s+(?:this|that)\s+counterparty\s+before",
    "counterparty.is_new",
)
_p(
    r"has\s+never\s+paid\s+(?:this|that|the)\s+(?:payee|counterparty)",
    "counterparty.is_new",
)
_p(
    r"have\s+never\s+paid\s+(?:this|that|the)\s+(?:payee|counterparty)",
    "counterparty.is_new",
)
_p(
    r"never\s+(?:sent|transferred)\s+money\s+to\s+(?:this|that|the)\s+payee",
    "counterparty.is_new",
)
_p(
    r"(?:the\s+)?first\s+time\s+(?:the\s+customer\s+)?(?:is\s+)?"
    r"(?:paying|pays|transfers|transferred|sends|sent)\s+"
    r"(?:money\s+)?(?:this|that|the)\s+(?:payee|counterparty)",
    "counterparty.is_new",
)
_p(
    r"transfer(?:red|s)?\s+to\s+a\s+payee\s+this\s+customer\s+has\s+never\s+paid",
    "counterparty.is_new",
)
_p(
    r"a\s+payee\s+(?:they|this\s+customer|the\s+customer)\s+have\s+never\s+paid",
    "counterparty.is_new",
)
_p(
    r"is\s+the\s+first\s+time\s+(?:the\s+customer\s+)?(?:is\s+)?"
    r"(?:paying|pays|transfers|transferred|sends|sent)\s+"
    r"(?:money\s+)?(?:this|that|the)\s+(?:payee|counterparty)",
    "counterparty.is_new",
)
_p(
    r"paying\s+a\s+payee\s+(?:they|the\s+customer|this\s+customer)\s+have\s+never\s+paid",
    "counterparty.is_new",
)
_p(
    r"new\s+payee",
    "counterparty.is_new",
)
_p(
    r"new\s+counterparty",
    "counterparty.is_new",
)
_p(
    r"unfamiliar\s+payee",
    "counterparty.is_new",
)
_p(
    r"payee\s+they\s+have\s+never\s+paid",
    "counterparty.is_new",
)
_p(
    r"payee\s+this\s+customer\s+has\s+never\s+paid",
    "counterparty.is_new",
)
_p(
    r"the\s+customer\s+has\s+never\s+paid\s+(?:this|that|the)\s+(?:payee|counterparty)",
    "counterparty.is_new",
)

# Counterparty confirmed fraud
_p(
    r"(?:the\s+)?(?:payee|counterparty)\s+(?:is|was|has\s+been)\s+"
    r"(?:confirmed\s+(?:as\s+)?(?:a\s+)?fraudster|known\s+(?:as\s+)?a\s+fraudster|"
    r"a\s+confirmed\s+fraudster|fraud)",
    "counterparty.confirmed_fraud",
)
_p(
    r"a\s+payee\s+(?:that\s+)?(?:the\s+)?analysts?\s+(?:have\s+)?confirmed\s+"
    r"(?:as\s+)?(?:a\s+)?fraudster",
    "counterparty.confirmed_fraud",
)
_p(
    r"counterparty\.confirmed_fraud",
    "counterparty.confirmed_fraud",
)

# Counterparty first_seen_days
_p(
    r"(?:the\s+)?(?:number\s+of\s+)?days\s+since\s+(?:the\s+customer\s+)?"
    r"(?:first\s+)?(?:paid|sent\s+money\s+to|transferred\s+to)\s+"
    r"(?:this|that|the)\s+(?:payee|counterparty)",
    "counterparty.first_seen_days",
)
_p(
    r"how\s+long\s+(?:ago|since)\s+the\s+customer\s+first\s+paid\s+"
    r"(?:this|that|the)\s+(?:payee|counterparty)",
    "counterparty.first_seen_days",
)
_p(
    r"days\s+since\s+the\s+customer\s+first\s+paid\s+(?:this|that|the)\s+"
    r"(?:payee|counterparty)",
    "counterparty.first_seen_days",
)

# mins since beneficiary add
_p(
    r"(?:the\s+)?(?:number\s+of\s+)?minutes\s+since\s+(?:the\s+customer\s+)?"
    r"(?:last|most\s+recently)\s+added\s+(?:this|that|the)\s+payee\s+"
    r"(?:as\s+)?a\s+beneficiary",
    "counterparty.mins_since_beneficiary_add",
)
_p(
    r"minutes\s+since\s+(?:the\s+customer\s+)?(?:last|most\s+recently)\s+added\s+"
    r"(?:this|that|the)\s+payee\s+(?:as\s+)?a\s+beneficiary",
    "counterparty.mins_since_beneficiary_add",
)
_p(
    r"how\s+long\s+(?:ago|since)\s+(?:the\s+customer\s+)?(?:last|most\s+recently)\s+"
    r"added\s+(?:this|that|the)\s+payee",
    "counterparty.mins_since_beneficiary_add",
)

# Account balance
_p(
    r"(?:the\s+)?(?:account'?s?\s+)?available\s+balance",
    "account.balance",
)
_p(
    r"the\s+balance\s+(?:of|on|in)\s+the\s+account",
    "account.balance",
)
_p(
    r"account\.balance",
    "account.balance",
)
_p(
    r"the\s+account\s+balance",
    "account.balance",
)

# txn.hour
_p(
    r"(?:the\s+)?hour\s+of\s+the\s+day\s+(?:of|when|that)\s+(?:the\s+)?"
    r"(?:event|transaction|payment)\s*(?:happened|occurred|was)?",
    "txn.hour",
)
_p(
    r"(?:the\s+)?hour\s+of\s+the\s+day\s+(?:of|when|that)\s+this\s+(?:event|"
    r"transaction|payment)\s*(?:happened|occurred|was)?",
    "txn.hour",
)
_p(
    r"(?:the\s+)?time\s+of\s+day\s+(?:of|when)\s+(?:the\s+)?"
    r"(?:event|transaction|payment)",
    "txn.hour",
)
_p(
    r"txn\.hour",
    "txn.hour",
)
_p(
    r"hour\s+of\s+the\s+day",
    "txn.hour",
)

# geo is home
_p(
    r"(?:the\s+)?(?:event|transaction|payment)?\s*geo(?:graphy|graphic)?\s+"
    r"(?:is|was|equals|matches)\s+(?:the\s+)?(?:customer'?s?\s+)?home\s+"
    r"(?:geo(?:graphy|graphic)?|area|location|city)",
    "txn.geo_is_home",
)
_p(
    r"(?:the\s+)?(?:event|transaction)\s+(?:happened|takes?\s+place|is)\s+in\s+"
    r"(?:the\s+)?(?:customer'?s?\s+)?home\s+(?:geo(?:graphy|graphic)?|area|location|city)",
    "txn.geo_is_home",
)
_p(
    r"the\s+geo(?:graphy|graphic)?\s+(?:matches|is\s+the\s+same\s+as)\s+"
    r"(?:the\s+)?home\s+geo(?:graphy|graphic)?",
    "txn.geo_is_home",
)
_p(
    r"is\s+in\s+(?:the\s+)?(?:customer'?s?\s+)?home\s+"
    r"(?:geo(?:graphy|graphic)?|area|location|city)",
    "txn.geo_is_home",
)
_p(
    r"txn\.geo_is_home",
    "txn.geo_is_home",
)

# amount pct of monthly avg
_p(
    r"(?:the\s+)?(?:amount|payment)\s+as\s+a\s+percentage\s+of\s+(?:the\s+)?"
    r"(?:customer'?s?\s+)?(?:average|avg)\s+monthly\s+(?:outgoing\s+)?"
    r"(?:spend|outgoings?)?",
    "txn.amount_pct_of_monthly_avg",
)
_p(
    r"(?:the\s+)?(?:amount|payment)\s+as\s+a\s+percentage\s+of\s+(?:the\s+)?"
    r"(?:customer'?s?\s+)?(?:average|avg)[-\s]?monthly\s+out",
    "txn.amount_pct_of_monthly_avg",
)
_p(
    r"percentage\s+of\s+(?:the\s+)?(?:customer'?s?\s+)?(?:average|avg)\s+"
    r"monthly\s+(?:outgoing\s+)?(?:spend|outgoings?)",
    "txn.amount_pct_of_monthly_avg",
)
_p(
    r"txn\.amount_pct_of_monthly_avg",
    "txn.amount_pct_of_monthly_avg",
)
_p(
    r"amount\s+as\s+a\s+percentage\s+of\s+the\s+monthly\s+average",
    "txn.amount_pct_of_monthly_avg",
)

# ---------------------------------------------------------------------------
# Event-field facts
# ---------------------------------------------------------------------------
_p(r"the\s+amount\s+of\s+(?:the|this)\s+(?:payment|event|transaction)", "event.amount")
_p(r"the\s+(?:payment|transaction)\s+amount", "event.amount")
_p(r"the\s+amount\s+(?:of|for)\s+(?:the|this)\s+(?:payment|transaction|transfer)", "event.amount")
_p(r"event\.amount", "event.amount")
_p(r"\bthe\s+amount\b", "event.amount")
_p(r"\bamount\b", "event.amount")

_p(r"the\s+account\s+(?:id|identifier|number)", "event.account_id")
_p(r"event\.account_id", "event.account_id")

_p(r"the\s+customer'?s?\s+segment", "event.customer.segment")
_p(r"customer\.segment", "event.customer.segment")
_p(r"the\s+customer\s+segment", "event.customer.segment")
_p(r"\bsegment\b", "event.customer.segment")

_p(r"the\s+customer'?s?\s+age\s+band", "event.customer.age_band")
_p(r"customer\.age_band", "event.customer.age_band")
_p(r"the\s+age\s+band", "event.customer.age_band")
_p(r"\bage\s+band\b", "event.customer.age_band")
_p(r"\bage\s+group\b", "event.customer.age_band")

_p(r"the\s+customer'?s?\s+home\s+(?:geo|geography|area|location|city)", "event.customer.home_geo")
_p(r"customer\.home_geo", "event.customer.home_geo")
_p(r"the\s+home\s+(?:geo|geography|area|location|city)", "event.customer.home_geo")

_p(r"the\s+customer'?s?\s+account\s+age", "event.customer.account_age_days")
_p(r"customer\.account_age_days", "event.customer.account_age_days")
_p(r"account\s+age\s+in\s+days", "event.customer.account_age_days")

_p(r"the\s+customer'?s?\s+last\s+active\s+days", "event.customer.last_active_days")
_p(r"customer\.last_active_days", "event.customer.last_active_days")
_p(r"days\s+since\s+(?:the\s+customer\s+)?was\s+last\s+active", "event.customer.last_active_days")
_p(r"days\s+since\s+the\s+customer\s+was\s+last\s+active", "event.customer.last_active_days")

_p(r"the\s+customer'?s?\s+average\s+monthly\s+out(?:going)?", "event.customer.avg_monthly_out")
_p(r"customer\.avg_monthly_out", "event.customer.avg_monthly_out")
_p(r"the\s+average\s+monthly\s+(?:outgoing|spend|outgoings?)", "event.customer.avg_monthly_out")

_p(r"the\s+customer'?s?\s+id", "event.customer.id")
_p(r"customer\.id", "event.customer.id")

_p(r"the\s+(?:event|transaction)'?s?\s+geo(?:graphy|graphic)?", "event.geo")
_p(r"event\.geo", "event.geo")
_p(r"\bgeo\b", "event.geo")

_p(r"the\s+device\s+(?:id|identifier)", "event.device_id")
_p(r"event\.device_id", "event.device_id")

_p(r"the\s+payment\s+rail", "event.rail")
_p(r"event\.rail", "event.rail")
_p(r"\brail\b", "event.rail")

_p(r"the\s+(?:payment\s+)?memo", "event.memo")
_p(r"event\.memo", "event.memo")
_p(r"\bmemo\b", "event.memo")

_p(r"the\s+counterparty'?s?\s+account\s+(?:id|number|identifier)", "event.counterparty.account_id")
_p(r"counterparty\.account_id", "event.counterparty.account_id")
_p(r"the\s+payee'?s?\s+account\s+(?:id|number|identifier)", "event.counterparty.account_id")

_p(r"the\s+counterparty'?s?\s+bank", "event.counterparty.bank")
_p(r"counterparty\.bank", "event.counterparty.bank")
_p(r"the\s+payee'?s?\s+bank", "event.counterparty.bank")

_p(r"the\s+counterparty'?s?\s+name", "event.counterparty.name")
_p(r"counterparty\.name", "event.counterparty.name")
_p(r"the\s+payee'?s?\s+name", "event.counterparty.name")

_p(r"the\s+agent\s+(?:id|identifier|number)", "event.agent_id")
_p(r"event\.agent_id", "event.agent_id")
_p(r"the\s+agent", "event.agent_id")

_p(r"the\s+card\s+(?:id|identifier|number)", "event.card_id")
_p(r"event\.card_id", "event.card_id")

_p(r"the\s+merchant'?s?\s+category", "event.merchant.category")
_p(r"merchant\.category", "event.merchant.category")
_p(r"the\s+merchant\s+category", "event.merchant.category")

_p(r"the\s+merchant'?s?\s+country", "event.merchant.country")
_p(r"merchant\.country", "event.merchant.country")

_p(r"the\s+merchant'?s?\s+id", "event.merchant.id")
_p(r"merchant\.id", "event.merchant.id")

_p(r"the\s+entry\s+mode", "event.entry_mode")
_p(r"event\.entry_mode", "event.entry_mode")
_p(r"the\s+card\s+entry\s+mode", "event.entry_mode")

_p(r"the\s+biller\s+category", "event.biller_category")
_p(r"event\.biller_category", "event.biller_category")

_p(r"the\s+source\s+country", "event.source_country")
_p(r"event\.source_country", "event.source_country")

_p(r"the\s+source", "event.source")
_p(r"event\.source", "event.source")

_p(r"the\s+login\s+(?:was\s+)?success(?:ful)?", "event.success")
_p(r"event\.success", "event.success")
_p(r"the\s+login\s+succeeded", "event.success")

_p(r"the\s+old\s+device", "event.old_device_id")
_p(r"event\.old_device_id", "event.old_device_id")

_p(r"the\s+new\s+device", "event.new_device_id")
_p(r"event\.new_device_id", "event.new_device_id")

_p(r"the\s+password\s+reset\s+method", "event.method")
_p(r"event\.method", "event.method")
_p(r"the\s+reset\s+method", "event.method")

_p(r"the\s+beneficiary'?s?\s+account\s+(?:id|number)", "event.beneficiary.account_id")
_p(r"beneficiary\.account_id", "event.beneficiary.account_id")

_p(r"the\s+beneficiary'?s?\s+bank", "event.beneficiary.bank")
_p(r"beneficiary\.bank", "event.beneficiary.bank")

_p(r"the\s+beneficiary'?s?\s+name", "event.beneficiary.name")
_p(r"beneficiary\.name", "event.beneficiary.name")

_p(r"the\s+referenced\s+(?:event\s+)?sequence", "event.ref_seq")
_p(r"event\.ref_seq", "event.ref_seq")

_p(r"the\s+(?:analyst'?s?\s+)?verdict", "event.verdict")
_p(r"event\.verdict", "event.verdict")

_p(r"the\s+event\s+type", "event.type")
_p(r"event\.type", "event.type")

# ---------------------------------------------------------------------------
# Features: time-since family
#
# Two ways the language says "minutes since X":
#   "minutes since the customer's latest SIM swap"     -> mins_since_sim_swap
#   "the customer's SIM was swapped 60 minutes ago"     -> mins_since_sim_swap
# The second form carries the elapsed time inside the phrase, so it is
# matched first and the number is handed to the operator parser.
# ---------------------------------------------------------------------------
_AGO = (
    r"(?:the\s+customer'?s?\s+)?"
    r"(?:latest\s+|most\s+recent\s+|last\s+)?"
    r"(?:SIM\s+(?:swap|was\s+swapped)|device\s+(?:change|was\s+changed)|"
    r"password\s+(?:reset|was\s+reset)|login\s+failed|failed\s+login|"
    r"successful\s+login|logged\s+in\s+successfully|"
    r"outgoing\s+payment\s+(?:was\s+)?made|money\s+was\s+sent\s+out|"
    r"an\s+outgoing\s+payment\s+was\s+made)"
    r"(?:\s+was)?"
)

_p(
    rf"(?:the\s+)?customer'?s?\s+{_AGO}\s+\d+\s*minutes?\s+ago",
    "__MINS_SINCE_AGO__",
)
_p(
    rf"the\s+{_AGO}\s+\d+\s*minutes?\s+ago",
    "__MINS_SINCE_AGO__",
)
_p(
    rf"{_AGO}\s+\d+\s*minutes?\s+ago",
    "__MINS_SINCE_AGO__",
)

_p(
    r"minutes\s+since\s+(?:the\s+customer'?s?\s+)?(?:latest\s+|most\s+recent\s+|"
    r"last\s+)*SIM\s+swap",
    "f.mins_since_sim_swap",
)
_p(
    r"minutes\s+since\s+(?:a|an|the)?\s*SIM\s+swap",
    "f.mins_since_sim_swap",
)
_p(r"f\.mins_since_sim_swap", "f.mins_since_sim_swap")

_p(
    r"minutes\s+since\s+(?:the\s+customer'?s?\s+)?(?:latest\s+|most\s+recent\s+|"
    r"last\s+)*device\s+change",
    "f.mins_since_device_change",
)
_p(r"f\.mins_since_device_change", "f.mins_since_device_change")

_p(
    r"minutes\s+since\s+(?:the\s+customer'?s?\s+)?(?:latest\s+|most\s+recent\s+|"
    r"last\s+)*failed\s+login",
    "f.mins_since_fail",
)
_p(
    r"minutes\s+since\s+(?:the\s+customer'?s?\s+)?(?:latest\s+|most\s+recent\s+|"
    r"last\s+)*login\s+failure",
    "f.mins_since_fail",
)
_p(r"f\.mins_since_fail", "f.mins_since_fail")

_p(
    r"minutes\s+since\s+(?:the\s+customer'?s?\s+)?(?:latest\s+|most\s+recent\s+|"
    r"last\s+)*successful\s+login",
    "f.mins_since_login",
)
_p(r"f\.mins_since_login", "f.mins_since_login")

_p(
    r"minutes\s+since\s+(?:the\s+)?(?:latest\s+|most\s+recent\s+|last\s+)*"
    r"outgoing\s+(?:payment|transaction)",
    "f.mins_since_out",
)
_p(r"f\.mins_since_out", "f.mins_since_out")

_p(
    r"minutes\s+since\s+(?:the\s+customer'?s?\s+)?(?:latest\s+|most\s+recent\s+|"
    r"last\s+)*password\s+reset",
    "f.mins_since_reset",
)
_p(r"f\.mins_since_reset", "f.mins_since_reset")

# new_device
_p(
    r"the\s+new\s+device\s+id\s+(?:from|of)\s+(?:the\s+)?(?:latest|most\s+recent|last)"
    r"\s+device\s+change",
    "f.new_device",
)
_p(
    r"(?:the\s+)?(?:customer'?s?\s+)?(?:latest|most\s+recent|last)\s+device\s+change"
    r"'?s?\s+new\s+device\s+id",
    "f.new_device",
)
_p(r"f\.new_device", "f.new_device")

# last_reset_method
_p(
    r"(?:the\s+)?(?:customer'?s?\s+)?(?:latest|most\s+recent|last)\s+password\s+reset"
    r"(?:\s+method)?",
    "f.last_reset_method",
)
_p(
    r"method\s+of\s+(?:the\s+)?(?:latest|most\s+recent|last)\s+password\s+reset",
    "f.last_reset_method",
)
_p(r"f\.last_reset_method", "f.last_reset_method")

# last memos
_p(
    r"memo\s+of\s+(?:the\s+)?(?:latest|most\s+recent|last)\s+transfer\b",
    "f.last_memo",
)
_p(r"(?:the\s+)?(?:latest|most\s+recent|last)\s+transfer'?s?\s+memo", "f.last_memo")
_p(r"f\.last_memo", "f.last_memo")

_p(
    r"memo\s+of\s+(?:the\s+)?(?:latest|most\s+recent|last)\s+outgoing\s+payment",
    "f.last_out_memo",
)
_p(
    r"memo\s+of\s+(?:the\s+)?(?:latest|most\s+recent|last)\s+MFS\s+cash[-\s]?out",
    "f.last_out_memo",
)
_p(r"f\.last_out_memo", "f.last_out_memo")

# ---------------------------------------------------------------------------
# Features: failed logins
#
# "failed to log in 2 or more times in the 45 minutes before this event"
#   -> fact f.failed_logins_45m, comparison gte 2
# The count and the window both live inside the phrase, so it gets its own
# placeholder and is resolved by the compiler.
# ---------------------------------------------------------------------------
_p(
    r"failed\s+to\s+log\s+in\s+(\d+)\s+or\s+more\s+times\s+in\s+the\s+"
    r"(\d+)\s+minutes?\s+before",
    "__FAILED_LOGINS_CV__",
)
_p(
    r"failed\s+(?:log[-\s]?ins?|login\s+attempts?)\s+(\d+)\s+or\s+more\s+times\s+"
    r"in\s+the\s+(\d+)\s+minutes?\s+before",
    "__FAILED_LOGINS_CV__",
)
_p(
    r"failed\s+(?:log[-\s]?ins?|login\s+attempts?)\s+in\s+the\s+(\d+)\s+"
    r"minutes?\s+before",
    "__FAILED_LOGINS_NV__",
)
_p(
    r"(?:number\s+of\s+)?(?:failed|unsuccessful)\s+(?:log[-\s]?ins?|login\s+attempts?)"
    r"\s+(?:in\s+the\s+)?(\d+)\s+minutes",
    "__FAILED_LOGINS_NV__",
)
_p(
    r"(?:number\s+of\s+)?(?:failed|unsuccessful)\s+(?:log[-\s]?ins?|login\s+attempts?)"
    r"\s+for\s+(?:the\s+)?same\s+customer\s+in\s+the\s+(\d+)\s+minutes",
    "__FAILED_LOGINS_NV__",
)
_p(r"f\.failed_logins_(\d+)m", "__FAILED_LOGINS_NV__")
_p(r"f\.failed_25m", "__FAILED_LOGINS_NV__")

# ---------------------------------------------------------------------------
# Features: device fan-in
# ---------------------------------------------------------------------------
_p(
    r"(?:number\s+of\s+)?distinct\s+customers?\s+(?:who\s+)?"
    r"(?:have\s+|has\s+|who\s+)?(?:used|logged\s+in\s+with|from)\s+"
    r"(?:the\s+)?same\s+device",
    "f.dev_people_60m",
)
_p(r"different\s+customers?\s+(?:on|from|using)\s+(?:the\s+)?same\s+device",
    "f.dev_people_60m")
_p(r"f\.dev_people_60m", "f.dev_people_60m")

_p(
    r"number\s+of\s+distinct\s+devices?\s+(?:used\s+)?(?:in\s+)?"
    r"(?:by\s+)?(?:the\s+)?(?:same\s+)?customer",
    "f.devices_60m",
)
_p(r"distinct\s+devices?\s+(?:the\s+)?customer\s+(?:has\s+)?(?:used|logged\s+in\s+from)",
    "f.devices_60m")
_p(r"f\.devices_60m", "f.devices_60m")

_p(
    r"(?:number\s+of\s+)?failed\s+log[-\s]?ins?\s+(?:on|from)\s+(?:the\s+)?same\s+device",
    "f.dev_fail_30m",
)
_p(r"f\.dev_fail_30m", "f.dev_fail_30m")

_p(
    r"(?:number\s+of\s+)?outgoing\s+payments?\s+(?:of\s+)?\d+\s*Taka\s+or\s+more\s+"
    r"(?:and\s+)?(?:from|on)\s+(?:the\s+)?same\s+device",
    "f.dev_big_60m",
)
_p(r"f\.dev_big_60m", "f.dev_big_60m")

# ---------------------------------------------------------------------------
# Features: card family
# ---------------------------------------------------------------------------
_p(
    r"(?:number\s+of\s+)?(?:small\s+)?card\s+transactions?\s+(?:of\s+)?"
    r"\d+\s*Taka\s+or\s+less\s+(?:on|from)\s+(?:the\s+)?same\s+card",
    "__SMALL_CARD__",
)
_p(r"f\.small_card_10m", "f.small_card_10m")

_p(
    r"(?:number\s+of\s+)?card\s+transactions?\s+(?:on|from)\s+(?:the\s+)?same\s+card",
    "__CARD_COUNT__",
)
_p(r"f\.card_30m", "__CARD_COUNT__")
_p(r"f\.card_cnt_5m", "__CARD_COUNT__")
_p(r"f\.card_count_10m", "__CARD_COUNT__")
_p(r"f\.card_txn_15m", "__CARD_COUNT__")

_p(
    r"largest\s+(?:card\s+)?(?:payment|transaction|amount)\s+on\s+(?:the\s+)?same\s+card",
    "__CARD_MAX__",
)
_p(
    r"(?:highest|maximum|largest)\s+card\s+(?:payment|transaction|amount)\s+"
    r"(?:on|from)\s+(?:the\s+)?same\s+card",
    "__CARD_MAX__",
)
_p(r"f\.card_max_120m", "__CARD_MAX__")
_p(r"f\.card_max_30m", "__CARD_MAX__")

# ---------------------------------------------------------------------------
# Features: cash-out family
# ---------------------------------------------------------------------------
_p(
    r"distinct\s+agents?\s+(?:used\s+)?(?:for|from)\s+MFS\s+cash[-\s]?outs?\s+"
    r"(?:from\s+)?(?:the\s+)?same\s+account",
    "f.agents_90m",
)
_p(r"f\.agents_90m", "f.agents_90m")

_p(
    r"number\s+of\s+MFS\s+cash[-\s]?outs?\s+(?:from\s+)?(?:the\s+)?same\s+account",
    "__CASH_COUNT__",
)
_p(
    r"number\s+of\s+MFS\s+cash[-\s]?outs?\s+by\s+(?:the\s+)?same\s+customer",
    "__CASH_COUNT_CUSTOMER__",
)
_p(
    r"number\s+of\s+MFS\s+cash[-\s]?outs?\s+(?:made\s+)?by\s+(?:the\s+)?"
    r"same\s+customer",
    "__CASH_COUNT_CUSTOMER__",
)
_p(
    r"MFS\s+cash[-\s]?outs?\s+by\s+(?:the\s+)?same\s+customer",
    "__CASH_COUNT_CUSTOMER__",
)
_p(r"f\.cashouts_10m", "__CASH_COUNT__")
_p(r"f\.cash_count_60m", "__CASH_COUNT_CUSTOMER__")

_p(
    r"(?:largest|highest|maximum)\s+MFS\s+cash[-\s]?out\s+(?:amount\s+)?"
    r"(?:from\s+)?(?:the\s+)?same\s+account",
    "__CASH_MAX__",
)
_p(r"f\.cash_max_45m", "__CASH_MAX__")

# ---------------------------------------------------------------------------
# Features: bill pay
# ---------------------------------------------------------------------------
_p(
    r"number\s+of\s+bill\s+payments?\s+(?:from\s+)?(?:the\s+)?same\s+account",
    "f.bills_20m",
)
_p(r"f\.bills_20m", "f.bills_20m")

# ---------------------------------------------------------------------------
# Features: customer amount
# ---------------------------------------------------------------------------
_p(
    r"(?:total\s+)?amount\s+(?:of\s+)?(?:transfers\s+and\s+log[-\s]?ins?|"
    r"transfers?\s+or\s+log[-\s]?ins?)\s+(?:for|from)\s+(?:the\s+)?same\s+customer",
    "f.cust_amt_60m",
)
_p(
    r"(?:total\s+)?amount\s+(?:of\s+)?(?:transfers\s+and\s+log[-\s]?ins?|"
    r"transfers?\s+or\s+log[-\s]?ins?)\s+(?:for|from)\s+(?:the\s+)?same\s+customer"
    r"[^.]*?\b\d+\s*minutes?\s+before",
    "f.cust_amt_60m",
)
_p(r"f\.cust_amt_60m", "f.cust_amt_60m")

_p(
    r"(?:largest|highest|maximum)\s+transfer\s+(?:amount\s+)?"
    r"(?:from\s+)?(?:the\s+)?same\s+account",
    "__TR_MAX__",
)
_p(
    r"(?:largest|highest|maximum)\s+transfer\s+amount\s+from\s+(?:the\s+)?"
    r"same\s+account",
    "__TR_MAX__",
)
_p(r"f\.tr_max_60m", "__TR_MAX__")

# ---------------------------------------------------------------------------
# Features: counterparty fan-in
# ---------------------------------------------------------------------------
_p(
    r"distinct\s+(?:senders?|sending\s+accounts?)\s+(?:that\s+)?(?:have\s+)?"
    r"(?:sent|paid)\s+(?:money\s+)?to\s+(?:the\s+)?same\s+payee",
    "__CP_SENDERS__",
)
_p(r"f\.cp_senders_30m", "__CP_SENDERS__")
_p(r"f\.senders_15m", "__CP_SENDERS__")
_p(r"f\.senders_to_cp_60m", "__CP_SENDERS__")

_p(
    r"number\s+of\s+distinct\s+payers?\s+(?:that\s+)?(?:have\s+)?(?:paid|sent)\s+"
    r"(?:money\s+)?(?:to\s+)?(?:the\s+)?same\s+payee",
    "f.payers_60m",
)
_p(
    r"distinct\s+payers?\s+(?:that\s+)?(?:have\s+)?(?:paid|sent)\s+(?:money\s+)?"
    r"(?:to\s+)?(?:the\s+)?same\s+payee",
    "f.payers_60m",
)
_p(r"f\.payers_60m", "f.payers_60m")

# ---------------------------------------------------------------------------
# Features: new-counterparty outgoing sum
# ---------------------------------------------------------------------------
_p(
    r"(?:total\s+)?amount\s+of\s+(?:earlier\s+)?transfers?\s+to\s+"
    r"(?:payees?\s+)?(?:they|the\s+customer)\s+(?:have\s+)?never\s+paid\s+before\s+"
    r"(?:in\s+the\s+)?\d+\s+minutes",
    "__OUT_NEW_SUM__",
)
_p(r"f\.out_new_sum_90m", "__OUT_NEW_SUM__")

# ---------------------------------------------------------------------------
# Features: outgoing counts/sums — resolved by window number
# ---------------------------------------------------------------------------
_p(
    r"(?:number\s+of\s+)?(?:total\s+)?outgoing\s+payments?[^.]*?"
    r"\b(\d+)\s*minutes?\s+before",
    "__OUT_COUNT__",
)
_p(
    r"(?:number\s+of\s+)?(?:total\s+)?outgoing\s+transactions?[^.]*?"
    r"\b(\d+)\s*minutes?\s+before",
    "__OUT_COUNT__",
)
_p(r"f\.out_count_(\d+)m", "__OUT_COUNT__")
_p(r"f\.out_cnt_60m", "__OUT_COUNT__")

_p(
    r"(?:the\s+)?(?:total\s+)?(?:amount|sum)\s+of\s+(?:the\s+)?(?:outgoing\s+)?"
    r"(?:payments?|transactions?)[^.]*?\b(\d+)\s*minutes?\s+before",
    "__OUT_SUM__",
)
_p(
    r"(?:the\s+)?(?:total\s+)?(?:amount|sum)\s+(?:of\s+)?(?:money\s+)?"
    r"(?:sent|paid)\s+out[^.]*?\b(\d+)\s*minutes?\s+before",
    "__OUT_SUM__",
)
_p(r"f\.out_sum_(\d+)m", "__OUT_SUM__")
_p(r"f\.out_sum_30m_inc", "__OUT_SUM_INC__")
_p(
    r"(?:the\s+)?(?:total\s+)?(?:amount|sum)\s+of\s+(?:the\s+)?(?:outgoing\s+)?"
    r"(?:payments?|transactions?)[^.]*?\b(\d+)\s*minutes?\s+before[^.]*?"
    r"(?:including|and\s+including|counting)\s+this\s+one",
    "__OUT_SUM_INC__",
)

# ---------------------------------------------------------------------------
# Compile the pattern list, longest first so that specific wins.
# ---------------------------------------------------------------------------
_COMPILED = sorted(
    ((re.compile(pat, re.IGNORECASE), fact) for pat, fact in FACT_PATTERNS),
    key=lambda kv: -len(kv[0].pattern),
)


def find_facts(text: str):
    """Return ``(matches, leftover_text)``.

    ``matches`` is a list of ``(start, end, fact, groups)`` tuples found in
    ``text``; ``leftover_text`` is the text with those spans blanked out so the
    boolean-structure parser can work on what remains.

    ``groups`` is the tuple of captured groups of the matching pattern, so a
    phrase can carry the number it talks about.
    """
    taken = [False] * len(text)
    matches = []
    for rx, fact in _COMPILED:
        for m in rx.finditer(text):
            s, e = m.start(), m.end()
            if any(taken[s:e]):
                continue
            for i in range(s, e):
                taken[i] = True
            matches.append((s, e, fact, m.groups()))
    matches.sort(key=lambda t: t[0])
    leftover = list(text)
    for s, e, _, _ in matches:
        for i in range(s, e):
            leftover[i] = " "
    return matches, "".join(leftover)
