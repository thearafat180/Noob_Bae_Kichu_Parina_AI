# NIGHT WATCH — Byte City Bank fraud decision service

A single deployed HTTPS backend that reads English fraud rules, turns them
into exact predicates, and answers every event of a simulated banking night
with one correct JSON response.

```
GET  /health   -> 200 {"status":"ok"}
POST /decide   -> one event JSON in, one response JSON out
```

Built for **BYTE CITY AI Hackathon, RUET CSE Fest 2K27 — Mission 01**.

---

## Quick start

```bash
pip install -r requirements.txt
python -m nightwatch.main            # http://0.0.0.0:8080
curl http://127.0.0.1:8080/health
```

Docker:

```bash
docker build -t night-watch .
docker run -p 8080:8080 night-watch
```

Deploy to a free tier (Render / Railway / Fly):

```bash
# Render: connect the repo, it reads render.yaml automatically.
# Railway: railway init && railway up   (reads railway.json)
# Fly:     fly launch --no-deploy --copy-config && fly deploy
```

Deployment manifests are included: `render.yaml`, `railway.json`, `fly.toml`
and `Dockerfile`.  Every one of them starts **one** worker, because a night's
state must never be split across processes.  The service is fully async, so a
single worker absorbs the grader's bursts.

---

## Layout

| Path | What it holds |
|---|---|
| `nightwatch/app.py` | HTTP surface: `/health` and `/decide` |
| `nightwatch/service.py` | Session store, ordering, gap timeout, idempotency |
| `nightwatch/session.py` | Per-night state, ledger, decision pipeline |
| `nightwatch/features.py` | Feature (`f.*`) and built-in fact computation |
| `nightwatch/compiler.py` | English rule text -> condition AST |
| `nightwatch/phrases.py` | The fact phrase table the compiler matches on |
| `nightwatch/keywords.py` | Keyword tables: features, facts, enums |
| `nightwatch/validation.py` | Event validation and error codes |
| `nightwatch/factmap.py` | Fact collection from a compiled condition |
| `tests/` | pytest suite + a night-file replayer |

---

## How a night is served

### Ordering

Every night gets one **sequencer** coroutine.  Incoming events are placed in
a pending buffer and consumed strictly in `seq` order; each request waits on
a future keyed by its own `seq`.

```
event seq=4 arrives   ─┐
event seq=3 arrives   ─┼─> pending ─> sequencer ─> answers in seq order
event seq=2 arrives   ─┘
```

When the sequencer wants seq *N* but *N* has not arrived, it waits at most
`config.gap_timeout_ms` (1500 ms).  If *N* arrives in time it is consumed
immediately; otherwise *N*'s slot is **given up** and the night moves on.  A
late copy of a given-up event gets `409 STALE_SEQ`.

Because the sequencer is the only thing that mutates a night, concurrent
requests against the same account can never overspend the balance — the
30-request rush hour is handled by ordering, not by locking.

### Idempotency

Each processed seq records the canonical payload (everything except
`received_at`) and the answer.

| Situation | Answer |
|---|---|
| Same seq, same payload | the first answer, repeated verbatim (a 422 repeats as 422) |
| Same seq, different payload | `409 PAYLOAD_MISMATCH` |
| Slot already given up | `409 STALE_SEQ` |

### Decision pipeline

For every valid, new money event, in order:

1. **Money in** — credit, `APPROVE` / `["NONE"]`.  Rules are not consulted.
2. **Frozen account** — `DECLINE` / `["ACCOUNT_FROZEN"]`.
3. **Funds** — available balance below the amount → `DECLINE` /
   `["INSUFFICIENT_FUNDS"]`.
4. **Rule engine** — evaluate the live ruleset.
5. **Hold capacity** — a `HOLD` beyond the hour's capacity becomes `APPROVE`
   with `["HOLD_CAPACITY_EXCEEDED"]`; `matched_rules` is unchanged.
6. **Freeze** — a final `DECLINE` whose matched rule says *freeze the
   account* adds the `FREEZE` action and freezes the account.
7. **Apply the money effect**, set `balance_after`, store the answer.

Non-money events skip the whole pipeline and answer
`{"decision":"ACK","reason_codes":["NONE"],"matched_rules":[],"actions":[]}`.

### Ledger

Available balance = opening − approved debits − reserved holds + credits.

| Event | Effect |
|---|---|
| `SALARY_CREDIT`, `REMITTANCE_IN` | credit (even to a frozen account) |
| `APPROVE` money-out | debit |
| `HOLD` money-out | reserve (lowers the available balance) |
| `DECLINE` money-out | none |
| `ANALYST_VERDICT` FRAUD | release the reservation to the sender |
| `ANALYST_VERDICT` LEGIT | capture it; credit an `INTERNAL` receiver |

A `FRAUD` verdict on a `TRANSFER` also marks the payee
(`counterparty.account_id`) as a fraudster, whatever was decided about that
transfer.  From then on `counterparty.confirmed_fraud` is true for every
transfer to that payee.

---

## The rule language

A ruleset arrives in `SESSION_START` (`config.rules`) and as a complete
replacement in each `RULES_UPDATE`:

```json
{
  "version": "R-1",
  "default": {"decision": "APPROVE", "reason": "NONE"},
  "rules": [{"id": "R-ATO-02", "priority": 10, "enabled": true, "text": "..."}]
}
```

`enabled: false` rules are skipped completely — they are not even compiled.
Rules are evaluated by `priority` ascending, ties broken by `id` ascending.

### Compilation

`nightwatch/compiler.py` turns one English `text` into

```json
{"id": "...", "when": {...}, "then": {"decision", "reason", "freeze"}, "stop": false}
```

The outcome (decision / reason / freeze / stop) may come first or last; both
orders are supported.  The condition becomes a tree of `all` / `any` / `not`
over leaf comparisons `{"fact", "op", "value"}`.

The compiler recognises the spoken forms the dialect uses:

| Spoken | Compiled |
|---|---|
| "the customer's SIM was swapped 60 minutes ago or less" | `f.mins_since_sim_swap lte 60` |
| "minutes since the customer's latest SIM swap is 60 or less" | `f.mins_since_sim_swap lte 60` |
| "the customer has failed to log in 2 or more times in the 45 minutes before this event" | `f.failed_logins_45m gte 2` |
| "the number of outgoing payments (transfers, MFS cash-outs, card payments or bill payments) from the same account in the 10 minutes before this one" | `f.out_count_10m` |
| "the amount is 50000 Taka or more" | `event.amount gte 50000` |
| "it's a transfer to a payee this customer has never paid before" | `counterparty.is_new eq true` |
| "it is not the case that ..." | `not` node |
| "either A or B" | `any` node |
| "both A and B" | `all` node |
| "all of these: A, B, C" | `all` node |
| "is one of A, B" / "is none of A, B" | `in` / `not_in` |
| "contains any of these, ignoring case: ..." | `contains_any` |
| "is missing or null" | `is_missing` |

A rule that cannot be compiled raises `COMPILATION_FAILED`:
`SESSION_START` → `422`, the night exists with **no** ruleset (every event
gets the ruleset's `default`); `RULES_UPDATE` → `422`, the previous ruleset
stays in force.  In both cases the event still takes its seq's turn, and a
duplicate repeats the `422`.

### Evaluation

* **Missing / null facts are false** for every operator except `is_missing`.
  A `not` around them turns the false into true.
* **Types are strict.**  Booleans are not numbers; `counterparty.is_new eq 1`
  never matches.  `eq` / `neq` compare only within the same JSON type.
* `in` / `not_in` / `contains_any`: an element of a different type never
  equals.  An empty list makes `in` false and `not_in` true.
* `contains_any` normalises both sides with Unicode NFC and lower-cases
  them before the substring test.
* `gt` / `gte` / `lt` / `lte` require a number on both sides.

### Combining matched rules

When several rules match (and no rule stopped the evaluation):

* the **final decision is the most severe** one matched
  (`DECLINE` > `HOLD` > `APPROVE`);
* **`reason_codes`** are the distinct reasons of all matched rules in
  evaluation order, with `NONE` dropped — `["NONE"]` when there are none;
* **`matched_rules`** are the matched rule ids in evaluation order;
* an `APPROVE` rule only participates in the severity comparison.

### The `facts` dict

`facts` holds the value of every **feature and built-in fact** read by any
**enabled** rule of the live ruleset, computed for this event, `null` when
missing.  It never echoes `event.*` fields, never includes disabled rules'
facts, and never includes features no rule reads.  The order is rule
evaluation order, then the order the facts appear inside each rule.

---

## Features

Features are computed from the history of **every valid, non-duplicate event
already processed this night**, in seq order, whatever decision it got.  A
past event counts only if it shares the current event's value at the
feature's key (account / customer / card / device / payee account); if the
current event has no value at that key, the feature is missing.  A past
event with no value at the key never counts.

"in the W minutes before this event" means past `ts` in `[t−W, t]`, both
ends included.  "Minutes since" is whole minutes rounded down.

| Keyword | Meaning |
|---|---|
| `f.agents_90m` | distinct `agent_id` over earlier `MFS_CASHOUT`, same account, 90 min |
| `f.bills_20m` | count of `BILL_PAY`, same account, 20 min |
| `f.card_30m` / `f.card_cnt_5m` / `f.card_count_10m` / `f.card_txn_15m` | count of `CARD_TXN`, same card |
| `f.card_max_120m` / `f.card_max_30m` | max `CARD_TXN` amount, same card |
| `f.cash_count_60m` | count of `MFS_CASHOUT`, same **customer**, 60 min |
| `f.cash_max_45m` | max `MFS_CASHOUT` amount, same account, 45 min |
| `f.cashouts_10m` | count of `MFS_CASHOUT`, same account, 10 min |
| `f.cp_senders_30m` / `f.senders_15m` / `f.senders_to_cp_60m` | distinct senders to the same payee account |
| `f.cust_amt_60m` | sum over `TRANSFER`/`LOGIN`, same customer, 60 min |
| `f.dev_big_60m` | count of `TRANSFER`/`MFS_CASHOUT` of at least 10000, same device, 60 min |
| `f.dev_fail_30m` | count of failed `LOGIN`, same device, 30 min |
| `f.dev_people_60m` | distinct customers on the same device, 60 min |
| `f.devices_60m` | distinct devices used by the same customer, 60 min |
| `f.failed_25m` / `f.failed_logins_{20,30,45,60}m` | count of failed `LOGIN`, same customer |
| `f.last_memo` / `f.last_out_memo` | memo of the latest earlier transfer / outgoing payment |
| `f.last_reset_method` | method of the latest earlier `PASSWORD_RESET` |
| `f.mins_since_device_change` / `_fail` / `_login` / `_out` / `_reset` / `_sim_swap` | whole minutes since that event |
| `f.new_device` | `new_device_id` of the latest earlier `DEVICE_CHANGE` |
| `f.out_cnt_60m` / `f.out_count_{10,15,20,25,30}m` | count of outgoing payments, same account |
| `f.out_new_sum_90m` | sum over earlier `TRANSFER` to a never-paid payee, 90 min |
| `f.out_sum_{15,30,60,90}m` / `f.out_sum_30m_inc` | sum of outgoing amounts, same account |
| `f.payers_60m` | distinct payers to the same payee account, 60 min |
| `f.small_card_10m` | count of `CARD_TXN` of at most 100, same card, 10 min |
| `f.tr_max_60m` | max `TRANSFER` amount, same account, 60 min |

### Built-in facts

| Keyword | Meaning |
|---|---|
| `account.balance` | available balance just before this event (money-out only) |
| `txn.hour` | Dhaka hour 0–23 of the event (money-out only) |
| `txn.geo_is_home` | `geo == customer.home_geo` exactly (money-out with a `geo`) |
| `txn.amount_pct_of_monthly_avg` | `floor(amount * 100 / max(1, avg_monthly_out))` |
| `counterparty.is_new` | `first_seen` is null (`TRANSFER` only) |
| `counterparty.first_seen_days` | Dhaka calendar days since `first_seen` |
| `counterparty.confirmed_fraud` | analysts confirmed the payee as a fraudster |
| `counterparty.mins_since_beneficiary_add` | minutes since this payee was added as a beneficiary |

---

## Error responses

| Status | Code | When |
|---|---|---|
| 400 | `MALFORMED_JSON` | the body is not valid JSON, or not an object |
| 400 | `MISSING_FIELD` | a required field is absent or null |
| 400 | `INVALID_FIELD` | wrong type or an impossible value |
| 400 | `UNKNOWN_TYPE` | the type is not an event type |
| 400 | `UNKNOWN_SESSION` | the session never had a `SESSION_START` |
| 400 | `UNKNOWN_ACCOUNT` | the account, or an `INTERNAL` counterparty, is not in `config.accounts` |
| 409 | `PAYLOAD_MISMATCH` | a known seq arrived with a different payload |
| 409 | `STALE_SEQ` | the night already moved past that slot |
| 422 | `COMPILATION_FAILED` | a ruleset could not be compiled |

An invalid (400) event changes no state, is not stored, and does **not**
take its seq's turn — a valid event with that seq may still arrive later.  A
`422` **does** take its seq's turn.

---

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The suite covers the decision pipeline, the ledger (credits, debits, holds,
reservations, internal transfers, analyst verdicts, freezes), hold capacity,
rule matching and severity, validation codes, ordering and gap timeout,
idempotency and duplicates, session isolation, the 30-request rush hour, and
the feature engine.

Replay a saved night file and diff it against the expected answers:

```bash
python -m tests.replay Night_Watch_Night_0.json
```

---

## Operational notes

* **One worker, on purpose.**  A night's state must never be split across
  processes.  The service is fully async, so a single worker comfortably
  handles the grader's concurrency.
* **State lives in memory.**  A restart loses a night in flight.  The
  service only has to stay up for the evaluation window, and the grader
  gives every night a fresh `session_id`.
* **Cold start** is well inside the 90 s budget: importing the service takes
  a fraction of a second.
* **Timeouts:** `/decide` answers well inside the 8 s budget.  The only
  deliberate wait is the 1500 ms gap timeout, and only when a seq is
  actually missing.
