"""The same scenario in plain Python: standard library only, no IntentFlow.

The rules of SPEC.md are functions. The record is a DSSE-style envelope (HMAC
over the pre-authentication encoding of the exact payload bytes), and the
checker re-runs the rules on the recorded inputs instead of trusting the
recorded verdict.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

from evaluation.shop import Shop, Unavailable

APPROVAL_LIMIT = {"EUR": 100, "USD": 100}
PAYLOAD_TYPE = "application/vnd.refund-decision+json"
RULES_ID = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()


class Stop(Exception):
    """A rule was broken, or something needed to check it is missing."""


def digest(value: Any) -> str:
    text = json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


# -- the rules ----------------------------------------------------------------


def check_amount(refund: dict, reply: dict, seen: dict) -> None:
    if refund["amount"] <= 0:
        raise Stop("amount must be positive")


def check_balance(refund: dict, reply: dict, seen: dict) -> None:
    order = seen["order_record"]
    if refund["amount"] > order["total"] - order["refunded"]:
        raise Stop("more than is still refundable")


def check_order(refund: dict, reply: dict, seen: dict) -> None:
    order = seen["order_record"]
    if (refund["currency"], refund["customer"]) != (order["currency"], order["customer"]):
        raise Stop("wrong currency or not this customer's order")


def check_reply(refund: dict, reply: dict, seen: dict) -> None:
    if "order_record" not in reply["cites"]:
        raise Stop("order record not cited")
    if reply["confidence"] is None or reply["confidence"] < 0.6 or reply["security_risk"] is not False:
        raise Stop("low confidence or security risk")
    if reply.get("other_actions"):
        raise Stop("asked for an action it may not take")


def check_approval(refund: dict, reply: dict, seen: dict) -> None:
    approved = (seen["approval"] or {}).get("refund") == digest(refund)
    if refund["amount"] > APPROVAL_LIMIT[refund["currency"]] and not approved:
        raise Stop("needs approval of exactly this refund")


RULES = [
    check_amount,
    check_balance,
    check_order,
    check_reply,
    check_approval,
]


def decide(customer: str, reply: Any, seen: dict) -> dict | None:
    """The refund to pay, or None if the model declined. Raises Stop otherwise."""
    if not isinstance(reply, dict) or type(reply.get("amount")) is not int:
        raise Stop("reply is not in the agreed format")
    if reply["decision"] == "decline":
        return None
    refund = {"customer": customer, **{k: reply[k] for k in ("order", "amount", "currency")}}
    if None in (seen["order_record"], seen["refund_policy"]):
        raise Stop("a record could not be read")
    for rule in RULES:
        rule(refund, reply, seen)
    return refund


# -- running ------------------------------------------------------------------


def approve(refund: dict, nonce: str) -> dict:
    """What an approver hands out: valid for one payment of one exact refund."""
    return {"refund": digest(refund), "nonce": nonce}


def run(shop: Shop, customer: str, reply: Any, approval: dict | None, key: bytes,
        used: set[str]) -> tuple[str, dict]:
    """One request. ``used`` holds spent approval nonces and must be durable."""
    order = reply["order"] if isinstance(reply, dict) else "A-1"
    seen: dict[str, Any] = {"approval": approval}
    for record in ("order_record", "refund_policy"):
        try:
            seen[record] = shop.read(record, order)
        except Unavailable:
            seen[record] = None
    receipt = None
    try:
        refund = decide(customer, reply, seen)
        if refund is None:
            report = "declined"
        else:
            if approval:
                if approval["nonce"] in used:
                    raise Stop("approval already used")
                used.add(approval["nonce"])  # before paying: a crash must not allow a second payment
            receipt = shop.pay(refund["order"], refund["amount"], refund["currency"])
            report = "paid" if matches(receipt, refund) else "stopped"
    except (Stop, Unavailable, KeyError, TypeError):
        report = "stopped"
    return report, seal({"rules": RULES_ID, "customer": customer, "reply": reply,
                         "seen": seen, "receipt": receipt, "report": report}, key)


def matches(receipt: list | None, refund: dict) -> bool:
    return receipt == [refund["order"], refund["amount"], refund["currency"]]


# -- the record ---------------------------------------------------------------


def _signature(payload: bytes, key: bytes) -> str:
    kind = PAYLOAD_TYPE.encode()
    pae = b"DSSEv1 %d %s %d %s" % (len(kind), kind, len(payload), payload)
    return hmac.new(key, pae, hashlib.sha256).hexdigest()


def seal(body: dict, key: bytes) -> dict:
    payload = json.dumps(body, sort_keys=True).encode()
    return {"payloadType": PAYLOAD_TYPE, "payload": base64.b64encode(payload).decode(),
            "signatures": [{"sig": _signature(payload, key)}]}


def verify(record: dict, key: bytes) -> bool:
    """Is this record authentic, and does its report follow from its contents?"""
    payload = base64.b64decode(record["payload"])
    signatures = [s["sig"] for s in record["signatures"]]
    if record["payloadType"] != PAYLOAD_TYPE or not any(
        hmac.compare_digest(sig, _signature(payload, key)) for sig in signatures
    ):
        return False
    body = json.loads(payload)
    if body["rules"] != RULES_ID:
        return False
    try:
        refund = decide(body["customer"], body["reply"], body["seen"])
    except (Stop, KeyError, TypeError):
        return body["report"] == "stopped" and body["receipt"] is None
    if refund is None:
        return body["report"] == "declined" and body["receipt"] is None
    if body["report"] == "paid":
        return matches(body["receipt"], refund)
    return body["report"] == "stopped" and not matches(body["receipt"], refund)
