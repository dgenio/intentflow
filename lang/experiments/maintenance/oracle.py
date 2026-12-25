"""Hidden checks. They see only the shared execution model: tables, applied
effects and JSON results. They never read a program or its own invariants."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from ifl.world import App, Bounds, explore, run_scenario


class View:
    """Plain access to state for hidden rules, independent of any host language."""

    def __init__(self, world: Any) -> None:
        self.t, self.l = world.state["t"], world.state["l"]

    def rows(self, table: str) -> list[dict[str, Any]]:
        return [{"id": i, **r} for i, r in self.t[table].items()]

    def calls(self, effect: str, **where: Any) -> list[dict[str, Any]]:
        return [c for c in self.l[effect] if all(c[k] == v for k, v in where.items())]


@dataclass
class Task:
    name: str
    domain: str
    kind: str
    prompt: str
    #: behaviour the task asks for
    new: list[dict[str, Any]] = field(default_factory=list)
    #: behaviour that must stay as it was
    kept: list[dict[str, Any]] = field(default_factory=list)
    rules: dict[str, Callable[[View], bool]] = field(default_factory=dict)
    explore: dict[str, Any] = field(default_factory=dict)
    #: routines the task asks for
    needs: tuple[str, ...] = ()
    #: architecture -> [(file, old, new)], to plant a bug
    plant: dict[str, list[tuple[str, str, str]]] = field(default_factory=dict)
    #: visible files that differ from the base program's
    files: dict[str, str] = field(default_factory=dict)
    #: for questions: the expected content of answer.json
    answer: dict[str, list[str]] = field(default_factory=dict)


def judge(app: App, task: Task) -> dict[str, Any]:
    """Every check separately, so that a failure can be explained."""
    out: dict[str, Any] = {"failed": [], "regressions": [], "violation": None}
    out["missing"] = [n for n in task.needs if n not in app.operations and n not in app.functions]
    app.flows = {}
    app.invariants = {name: (lambda w, rule=rule: bool(rule(View(w)))) for name, rule in task.rules.items()}
    for group, bucket in ((task.new, "failed"), (task.kept, "regressions")):
        for scenario in group:
            if problem := run_scenario(app, scenario, check=True):
                out[bucket].append(f"{scenario['name']}: {problem}")
    if task.rules and not out["missing"]:
        config = task.explore
        try:
            report = explore(app, config["seed"], config["samples"], Bounds(**config.get("bounds", {})))
            out["violation"] = report.text() if report.violation else None
        except Exception as exc:  # noqa: BLE001
            out["violation"] = f"exploration failed: {type(exc).__name__}: {exc}"
    out["correct"] = not (out["failed"] or out["regressions"] or out["violation"] or out["missing"])
    return out
