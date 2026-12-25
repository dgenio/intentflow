"""The evaluation package must stay reproducible, independent, and honest."""

from __future__ import annotations

import ast
import json
from pathlib import Path

from evaluation import run

FOLDER = Path(run.__file__).parent


def test_results_match_the_recorded_tables(capsys) -> None:
    # Drift in either direction fails: RESULTS.md may not claim more, or less,
    # than what the code does today.
    assert run.main([]) == 0, capsys.readouterr().err


def test_drift_is_reported(monkeypatch, capsys) -> None:
    monkeypatch.setattr(run, "recorded", lambda: "something else")
    assert run.main([]) == 1
    assert "DRIFT" in capsys.readouterr().err


def test_baseline_does_not_use_intentflow() -> None:
    for name in ("baseline.py", "shop.py"):
        for node in ast.walk(ast.parse((FOLDER / name).read_text(encoding="utf-8"))):
            modules = (
                [alias.name for alias in node.names]
                if isinstance(node, ast.Import)
                else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            )
            assert not [m for m in modules if m.split(".")[0] == "intentflow"]


def test_every_case_has_a_hand_written_expectation() -> None:
    cases = json.loads((FOLDER / "cases.json").read_text(encoding="utf-8"))
    ids = [case["id"] for group in ("decisions", "records", "mistakes") for case in cases[group]]
    assert len(ids) == len(set(ids)) == 40
    for case in cases["decisions"]:
        assert len(case["report"]) == len(case["requests"])
        assert set(case["report"]) <= {"paid", "declined", "stopped"}
