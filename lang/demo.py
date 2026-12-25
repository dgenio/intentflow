"""A payment ledger changed through semantic edits. No model and no network needed.

    cd lang && python3 demo.py

Every command is really run, on a temporary copy; the output is what the tools print.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ALLOW_TOO_MUCH = """set refund/s2 amount <= refundable(payment) => amount <= payment.amount"""
UNKNOWN_FIELD = """after cancel/s2
  payment.reason = "asked"
"""
FEE = """
add-field Payment fee int = 0
add
  # The shop keeps a fee, which is not refunded. It can only be set before the money is taken.
  operation set_fee(payment: ref Payment, fee: int) {
    require payment.status == created else bad_status
    require fee >= 0 and fee < payment.amount else bad_amount
    payment.fee = fee
  }
set refundable/s3 payment.amount - => payment.amount - payment.fee -
add
  invariant fee_is_kept: all p in Payment: sum(c.amount for c in repay where c.refund.payment == p) <= p.amount - p.fee
"""
GOODWILL = """
replace refunds_within_payment
  invariant refunds_within_payment:
    all p in Payment: sum(c.amount for c in repay where c.refund.payment == p) <= p.amount + 5
set refundable/s3 payment.amount - payment.fee => payment.amount + 5
delete fee_is_kept
"""


def step(call: str, *effects: str, **args: object) -> dict:
    return {"call": call, "args": args, **({"effects": list(effects)} if effects else {})}


def main() -> int:
    with tempfile.TemporaryDirectory() as directory:
        root, codes = Path(directory), []

        def ifl(*args: str, stdin: str = "") -> str:
            run = subprocess.run([sys.executable, "-m", "ifl", "-C", str(root), *args], input=stdin, capture_output=True, text=True, cwd=HERE)
            shown = [f"'{a}'" if " " in a else a for a in args]
            print(f"\n$ ifl {' '.join(shown)}" + (f" <<EOF\n{stdin.strip()}\nEOF" if stdin else ""))
            print(run.stdout + run.stderr, end="")
            codes.append(run.returncode)
            return run.stdout

        def title(text: str) -> None:
            print(f"\n\n=== {text} ===")

        example = HERE / "examples" / "payments"
        (root / "explore.json").write_text((example / "explore.json").read_text())
        graph = [sys.executable, "-m", "ifl", "convert", "graph", str(example / "program.ifl")]
        (root / "program.json").write_text(subprocess.run(graph, capture_output=True, text=True, cwd=HERE, check=True).stdout)

        title("1. The program, and what checking it means")
        ifl("overview")
        ifl("check")

        title("2. It runs: a repeated request, a lost answer, a refund")
        steps = [
            step("create_payment", order="o1", amount=30),
            step("create_payment", order="o1", amount=30),
            step("capture", "unknown:applied", payment="Payment-1"),
            step("reconcile"),
            step("refund", "ok", payment="Payment-1", amount=10),
        ]
        ifl("run", json.dumps(steps))
        ifl("run", json.dumps([*steps[:3], {**step("capture", payment="Payment-1"), "fails": "bad_status"}]))

        title("3. What would a change to refunds touch?")
        ifl("deps", "refundable")
        ifl("show", "refund")

        title("4. An edit that is not well formed changes nothing")
        ifl("edit", stdin=UNKNOWN_FIELD)

        title("5. An edit that breaks a rule is not committed, and comes with a counterexample")
        ifl("edit", stdin=ALLOW_TOO_MUCH)
        ifl("log")
        ifl("discard")

        title("6. A new business rule, as one change")
        ifl("edit", stdin=FEE)

        title("7. Changing an existing rule must be said out loud")
        ifl("edit", stdin=GOODWILL)
        ifl("edit", "--change-contracts", stdin=GOODWILL)

        title("8. History by meaning, not by lines")
        log = ifl("log")
        ifl("diff", *[line.split()[0] for line in log.splitlines()[:2]])
        ifl("rollback", log.splitlines()[1].split()[0])
        ifl("check")
    expected = [0, 0, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1, 0, 0, 0, 0, 0]
    if codes != expected:
        print(f"\nThis did not go as described: exit codes {codes}, expected {expected}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
