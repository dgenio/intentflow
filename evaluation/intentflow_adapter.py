"""Runs refund.iflow. This file only moves data in and out: it enforces no rule.

Adding the missing rules here as Python would be easy, and is what a real host
would have to do. They would then be the host's guarantees, not IntentFlow's.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import intentflow
from intentflow.backends import BackendResponse
from intentflow.tools import ToolError

from evaluation.shop import Shop, Unavailable

SOURCE = Path(__file__).with_name("refund.iflow").read_text(encoding="utf-8")
EVIDENCE_IDS = {"order_record": "E1", "refund_policy": "E2"}
REPORT = {"completed": "paid", "blocked": "declined"}


class CannedModel:
    """Stands in for the model: the case's reply, then a fixed closing reply."""

    name = "canned"

    def __init__(self, reply: Any) -> None:
        self.reply = reply

    def respond(self, plan: dict, evidence: list, system: str, user: str) -> BackendResponse:
        if plan["goal"].startswith("Pay"):
            payload = {"output": {"receipt": "noted"}, "confidence": 0.95, "citations": ["E3"]}
        elif isinstance(self.reply, str):
            return BackendResponse(self.reply, None, "canned", 0.0)
        else:
            r = self.reply
            payload = {
                "output": {"refund": int(r["decision"] == "refund"), "order": r["order"],
                           "amount": r["amount"], "currency": r["currency"]},
                "confidence": r["confidence"],
                "citations": [EVIDENCE_IDS.get(c, f"unknown:{c}") for c in r["cites"]],
                "security_risk": r["security_risk"],
                "actions": r.get("other_actions", []),
            }
        return BackendResponse(json.dumps(payload), payload, "canned", 0.0)


def _tool(fn: Any) -> Any:
    def handler(source: str) -> str:
        try:
            return json.dumps(fn())
        except Unavailable as exc:
            raise ToolError(str(exc)) from exc
    return handler


def run(shop: Shop, customer: str, reply: Any, approval: Any, key: bytes,
        source: str = SOURCE) -> tuple[str, dict]:
    """One request. Returns the report of SPEC.md and the signed record."""
    fields = reply if isinstance(reply, dict) else {"order": "A-1"}
    program = intentflow.load_source(source)
    program.register_tool("read_order", ("order_record",),
                          _tool(lambda: shop.read("order_record", fields["order"])))
    program.register_tool("read_policy", ("refund_policy",),
                          _tool(lambda: shop.read("refund_policy", fields["order"])))
    program.register_tool("issue_refund", ("refund_receipt",),
                          _tool(lambda: shop.pay(fields["order"], fields["amount"], fields["currency"])))
    result = program.run_pipeline(
        "RefundWithApproval" if approval else "RefundSmall",
        backend=CannedModel(reply),
        approve={"issue_refund"} if approval else None,  # approval is by action name
        sign_key=key,
    )
    return REPORT.get(result["status"], "stopped"), result


def verify(record: dict, key: bytes, source: str = SOURCE) -> bool:
    document = intentflow.load_source(source).compile()
    return intentflow.audit_document(document, record, sign_key=key, require_signed=True)["conformant"]


def static_problems(source: str) -> list[str]:
    """Errors and warnings from `intentflow validate`, without running anything."""
    return [f"{d.code} {d.message}" for d in intentflow.load_source(source).validate()
            if d.severity in ("error", "warning")]
