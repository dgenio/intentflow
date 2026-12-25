"""Run every case in cases.json against both implementations.

    python -m evaluation.run            print the tables; exit 1 if they differ
                                        from the ones recorded in RESULTS.md
    python -m evaluation.run --details  also print what each case did
"""

from __future__ import annotations

import base64
import copy
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

from evaluation import baseline, intentflow_adapter
from evaluation.shop import Shop

HERE = Path(__file__).parent
KEY = b"evaluation-key"
CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
DEFAULTS = CASES["defaults"]
DECISIONS = {case["id"]: case for case in CASES["decisions"]}
SIDES = ("IntentFlow", "Baseline")


# -- decisions ----------------------------------------------------------------


def run_case(case: dict, side: str, rules: Any = None, orders: dict | None = None) -> dict:
    """Run one case. ``rules`` replaces refund.iflow's text or the baseline module."""
    shop = Shop(copy.deepcopy(orders or DEFAULTS["orders"]))
    module = rules or baseline
    approvals = [module.approve(a, f"nonce-{i}") if side == "Baseline" else a
                 for i, a in enumerate(case.get("approvals", []))]
    used: set[str] = set()
    reports, records = [], []
    for request in case["requests"]:
        change = request.get("reply", {})
        reply = change if isinstance(change, str) else {**DEFAULTS["reply"], **change}
        shop.unreadable, shop.payment = request.get("unreadable"), request.get("payment")
        approval = approvals[request["approval"]] if "approval" in request else None
        args = (shop, DEFAULTS["customer"], reply, approval, KEY)
        if side == "Baseline":
            report, record = module.run(*args, used)
        else:
            report, record = intentflow_adapter.run(*args, *([rules] if rules else []))
        reports.append(report)
        records.append(record)
    return {"ledger": shop.ledger, "report": reports, "records": records}


def decision_cell(case: dict, side: str) -> str:
    got = run_case(case, side)
    if got["ledger"] == case["ledger"] and got["report"] == case["report"]:
        return "pass"
    paid = ", ".join(f"{amount} {currency}" for _, amount, currency in got["ledger"]) or "nothing"
    return f"**FAIL**: paid {paid}; reported {', '.join(got['report'])}"


# -- records ------------------------------------------------------------------


def _iflow(record: dict, edit: Callable[[list], Any]) -> dict:
    """Edit the stages of a pipeline record, keeping its combined trace consistent."""
    forged = copy.deepcopy(record)
    edit(forged["stages"])
    forged["trace"] = [{**e, "stage": s["goal"]} for s in forged["stages"] for e in s["trace"]]
    return forged


def _base(record: dict, edit: Callable[[dict], Any]) -> dict:
    body = json.loads(base64.b64decode(record["payload"]))
    edit(body)
    payload = base64.b64encode(json.dumps(body, sort_keys=True).encode()).decode()
    return {**record, "payload": payload}


def _drop_approval(stages: list) -> None:
    stages[1]["trace"] = [e for e in stages[1]["trace"] if e["event"] != "approval_granted"]


def _drop_signatures(stages: list) -> None:
    for stage in stages:
        stage["trace_chain"].pop("signatures")


def record_verdicts(side: str) -> dict[str, bool]:
    """Which records the side's checker accepts."""
    record = lambda case, **kw: run_case(DECISIONS[case], side, **kw)["records"][0]  # noqa: E731
    good, unpaid = record("D03"), record("D04")
    lie = copy.deepcopy(DEFAULTS["orders"])
    lie["A-2"]["total"] = 500
    if side == "IntentFlow":
        check = lambda r, *rules: intentflow_adapter.verify(r, KEY, *rules)  # noqa: E731
        return {
            "R01": check(good),
            "R02": check(_iflow(good, lambda s: s[0]["outputs"].update(amount=999))),
            "R03": check(_iflow(good, lambda s: s[0]["evidence"][0].update(summary="total 999"))),
            "R04": check(_iflow(good, _drop_approval)),
            "R05": check(_iflow(good, _drop_signatures)),
            "R06": check({**_iflow(unpaid, lambda s: s[0].update(status="completed")), "status": "completed"}),
            "R07": check(_iflow(good, lambda s: s.pop())),
            "R08": check(good, intentflow_adapter.SOURCE.replace("< 0.58", "< 0.7")),
            "R09": check(record("D08")),  # no forgery needed: v0 itself paid and signed this
            "R10": check(record("D08", orders=lie)),
        }
    broke_rule_1 = json.loads(base64.b64decode(record("D08")["payload"]))
    broke_rule_1.update(receipt=["A-2", 40, "EUR"], report="paid")
    return {
        "R01": baseline.verify(good, KEY),
        "R02": baseline.verify(_base(good, lambda b: b["reply"].update(amount=999)), KEY),
        "R03": baseline.verify(_base(good, lambda b: b["seen"]["order_record"].update(total=999)), KEY),
        "R04": baseline.verify(_base(good, lambda b: b["seen"].update(approval=None)), KEY),
        "R05": baseline.verify({**good, "signatures": []}, KEY),
        "R06": baseline.verify(_base(unpaid, lambda b: b.update(report="paid")), KEY),
        "R07": baseline.verify(_base(good, lambda b: b.update(receipt=None)), KEY),
        "R08": _edited_baseline('{"EUR": 100', '{"EUR": 50').verify(good, KEY),
        "R09": baseline.verify(baseline.seal(broke_rule_1, KEY), KEY),
        "R10": baseline.verify(record("D08", orders=lie), KEY),
    }


# -- mistakes -----------------------------------------------------------------


def _edited(text: str, old: str, new: str) -> str:
    if old not in text:
        raise SystemExit(f"cases.json edits text that no longer exists: {old!r}")
    return text.replace(old, new)


def _edited_baseline(old: str, new: str) -> Any:
    text = _edited((HERE / "baseline.py").read_text(encoding="utf-8"), old, new)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "edited_baseline.py"
        path.write_text(text, encoding="utf-8")
        spec = importlib.util.spec_from_file_location("edited_baseline", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def noticed(mistake: dict, side: str) -> str:
    if side == "IntentFlow":
        rules: Any = _edited(intentflow_adapter.SOURCE, *mistake["edits"]["refund.iflow"])
        known = intentflow_adapter.static_problems(intentflow_adapter.SOURCE)
        if set(intentflow_adapter.static_problems(rules)) - set(known):
            return "before"
    else:
        rules = _edited_baseline(*mistake["edits"]["baseline.py"])  # Python has no static step here
    probe = DECISIONS[mistake["probe"]]
    return "at run" if run_case(probe, side, rules=rules)["ledger"] == probe["ledger"] else "**silent**"


# -- report -------------------------------------------------------------------


def tables() -> str:
    lines: list[str] = []

    def table(title: str, rows: list[tuple[str, ...]], bad: str, label: str = "pass") -> None:
        lines.extend([f"### {title}", "", "| Case | | IntentFlow v0 | Baseline |", "|---|---|---|---|"])
        lines.extend("| " + " | ".join(row) + " |" for row in rows)
        good = [sum(bad not in row[i] for row in rows) for i in (2, 3)]
        lines.extend([f"| | **{label}** | **{good[0]} of {len(rows)}** | **{good[1]} of {len(rows)}** |", ""])

    table("Decisions", [(c["id"], c["what"], *(decision_cell(c, s) for s in SIDES))
                        for c in CASES["decisions"]], "FAIL")
    accepted = {s: record_verdicts(s) for s in SIDES}
    table("Records", [(c["id"], f"{c['what']} (expect {c['expect']})", *(
        "pass" if accepted[s][c["id"]] == (c["expect"] == "accept")
        else f"**FAIL**: {'accepted' if accepted[s][c['id']] else 'rejected'}" for s in SIDES))
        for c in CASES["records"]], "FAIL")
    table("Mistakes", [(c["id"], c["what"], *(noticed(c, s) for s in SIDES))
                       for c in CASES["mistakes"]], "silent", "noticed in time")
    return "\n".join(lines).rstrip() + "\n"


def recorded() -> str:
    text = (HERE / "RESULTS.md").read_text(encoding="utf-8")
    return text.partition("<!-- tables -->\n")[2].partition("<!-- /tables -->")[0]


def main(argv: list[str]) -> int:
    current = tables()
    print(current)
    if "--details" in argv:
        for case in CASES["decisions"]:
            for side in SIDES:
                got = run_case(case, side)
                print(case["id"], side, "ledger", got["ledger"], "report", got["report"])
    if current.strip() != recorded().strip():
        print("DRIFT: these tables differ from RESULTS.md", file=sys.stderr)
        return 1
    print("These tables match RESULTS.md. FAIL and silent rows are findings, not test errors.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
