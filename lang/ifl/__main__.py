"""Command line and MCP server for one IntentFlow language project."""

from __future__ import annotations

import argparse
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any

from .edit import HELP, EditError
from .host import ProgramError, compile_program
from .interp import interpreted
from .project import Project, check_steps
from .syntax import Program, SyntaxProblem, parse_program, print_program
from .values import encode
from .world import Crash, Fail, Script, Undecided, Violation, explain, run_call, run_scenario


def build() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ifl", description=__doc__)
    parser.add_argument("-C", dest="root", default=".", help="project directory")
    sub = parser.add_subparsers(dest="command", required=True)
    guide = sub.add_parser("guide", help="the language on one page; `guide idioms`: writing and using idioms")
    guide.add_argument("topic", nargs="?", choices=["idioms"])
    sub.add_parser("status", help="what is done, open, refused and believed: start here if you did not see the work so far")
    sub.add_parser("overview", help="every declaration, one line each")
    show = sub.add_parser("show", help="full text of the named declarations, or of everything")
    show.add_argument("names", nargs="*")
    deps = sub.add_parser("deps", help="what a declaration, Table.field or effect depends on and affects")
    deps.add_argument("name")
    edit = sub.add_parser(
        "edit",
        help="apply edits from stdin, check, and commit if everything passes",
        epilog=HELP,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    edit.add_argument("--at", metavar="REV", help="refuse unless the program is at this revision")
    edit.add_argument("--since", metavar="REV", help="the edits were written for REV: refuse only if later changes touch the same things")
    edit.add_argument("--change-contracts", action="store_true", help="allow changes to invariants, laws, ensures and flows")
    edit.add_argument("--dry-run", action="store_true", help="report what would happen, and change nothing")
    edit.add_argument("--ask", action="store_true", help="also show, with small cases, choices of this change that no law or invariant makes")
    sub.add_parser("check", help="type-check, run tests, test laws, explore")
    attempt = sub.add_parser("try", help="try expressions for an open ?HOLE, and show what tells them apart")
    attempt.add_argument("hole")
    attempt.add_argument("options", nargs="+")
    idioms = sub.add_parser("idioms", help="list the idioms of library.ifl, or show the named ones")
    idioms.add_argument("names", nargs="*")
    note = sub.add_parser("note", help="record something no check covers: a question, an assumption, a decision")
    note.add_argument("kind", choices=["question", "assumption", "decision"])
    note.add_argument("text")
    note.add_argument("--about", nargs="*", default=[], metavar="NAME", help="it is marked stale when these change")
    sub.add_parser("release", help="check that nothing is open, broken or untested, and write the program as Python")
    diff = sub.add_parser("diff", help="semantic diff between revisions (default: the last change)")
    diff.add_argument("revisions", nargs="*")
    sub.add_parser("log", help="list revisions")
    rollback = sub.add_parser("rollback", help="go back to a revision, as a new one")
    rollback.add_argument("revision")
    sub.add_parser("discard", help="drop the draft")
    call = sub.add_parser("call", help="call one fn or operation with JSON arguments")
    call.add_argument("name")
    call.add_argument("args", nargs="?", default="{}")
    run = sub.add_parser("run", help="run scenario steps (JSON, or - for stdin) and print the final state")
    run.add_argument("steps")
    convert = sub.add_parser("convert", help="print the program as text, graph or python")
    convert.add_argument("to", choices=["text", "graph", "python"])
    convert.add_argument("source", nargs="?", help="an .ifl file to read instead of the project")
    sub.add_parser("mcp", help="serve these commands to an agent over stdio")
    return parser


def execute(args: argparse.Namespace, stdin: str = "") -> tuple[bool, str]:
    if args.command == "guide":
        return True, (Path(__file__).parent / ("idioms.md" if args.topic else "guide.md")).read_text().rstrip()
    if args.command == "convert" and args.source:
        program = parse_program(Path(args.source).read_text())
    else:
        project = Project(args.root)
        simple = {
            "overview": lambda: project.overview(),
            "show": lambda: project.show(*args.names),
            "deps": lambda: project.deps(args.name),
            "diff": lambda: project.diff(*args.revisions[:2]),
            "log": lambda: project.log(),
            "rollback": lambda: project.rollback(args.revision),
            "discard": lambda: project.discard(),
            "idioms": lambda: project.idioms(*args.names),
            "note": lambda: project.note(args.kind, args.text, args.about),
        }
        if args.command in simple:
            return True, simple[args.command]()
        if args.command in ("check", "status", "release"):
            return getattr(project, args.command)()
        if args.command == "try":
            return project.attempt(args.hole, args.options)
        if args.command == "edit":
            return project.edit(stdin, args.at, args.change_contracts, args.dry_run, args.since, args.ask)
        program = project.whole(project.load())
    if args.command == "convert" and args.to == "graph":
        return True, json.dumps(program, indent=1)
    if args.command == "convert" and args.to == "text":
        return True, print_program(program).rstrip()
    app, compiled = compile_program(program)
    if args.command == "call":
        params = (app.functions.get(args.name) or app.operations.get(args.name) or [None])[0]
        if params is None:
            raise EditError(f"no fn or operation {args.name!r}")
        given = json.loads(args.args)
        if not isinstance(given, dict):
            raise EditError(f"arguments to {args.name} must be a JSON object")
        if set(given) != set(params):
            raise EditError(f"{args.name} takes {', '.join(params) or 'nothing'}")
        values = {k: app.schema.decode(params[k], v) for k, v in given.items()}
        try:
            return True, json.dumps(encode(run_call(app, app.empty_state(), args.name, values, Script([]))))
        except Fail as exc:
            return False, f"fails {exc.code}"
        except Undecided:
            return False, stopped(program, args.name, values)
        except (Violation, Exception) as exc:  # noqa: BLE001 - reported, not swallowed
            return False, explain(exc)
    if args.command == "run":
        seen: dict[str, Any] = {}
        app.invariants["_"] = lambda world: bool(seen.update(world.state) or True)
        steps = json.loads(stdin if args.steps == "-" else args.steps)
        check_steps(steps, "run")
        problem = run_scenario(app, {"steps": steps}, check=True)
        rows = {i: r for t in seen.get("t", {}).values() for i, r in t.items()}
        lines = [f"{i}: {json.dumps(encode(r))}" for i, r in rows.items()]
        lines += [f"applied {e}: {json.dumps(encode(c))}" for e, calls in seen.get("l", {}).items() for c in calls]
        return not problem, "\n".join([problem or "ran to the end", *lines])
    return True, compiled.source.rstrip()


def stopped(program: Program, name: str, values: dict[str, Any]) -> str:
    """Where a call reached a hole, and the computation that is left."""
    app = interpreted(program)
    try:
        run_call(app, app.empty_state(), name, values, Script([]))
    except Undecided as exc:
        return "\n".join([exc.text(), "left to do:", *(f"  {line}" for line in exc.waiting)])
    raise AssertionError("the two backends disagree about reaching a hole")


def guarded(args: argparse.Namespace, stdin: str = "") -> tuple[bool, str]:
    try:
        return execute(args, stdin)
    except json.JSONDecodeError as exc:
        return False, f"not valid JSON: {exc}"
    except (EditError, SyntaxProblem, ProgramError, ValueError) as exc:
        return False, str(exc)


# -- MCP over stdio: one tool per command -------------------------------------

_TEXT = {"type": "string"}
_FLAG = {"type": "boolean"}
TOOLS: dict[str, tuple[str, dict[str, Any], list[str]]] = {
    "guide": ("The language on one page. Read this first. topic `idioms`: writing and using idioms.", {"topic": _TEXT}, []),
    "status": ("What is done, open, refused and believed. Start here if you did not see the work so far.", {}, []),
    "overview": ("List every declaration, one line each.", {}, []),
    "show": ("Full text, with statement ids, of named declarations (all if empty).", {"names": {"type": "array", "items": _TEXT}}, []),
    "deps": ("What a declaration, Table.field or effect depends on and affects.", {"name": _TEXT}, ["name"]),
    "edit": (
        f"Apply edits, all or nothing, check, and commit if everything passes. Edits:\n{HELP}",
        {"edits": _TEXT, "at": _TEXT, "since": _TEXT, "change_contracts": _FLAG, "dry_run": _FLAG, "ask": _FLAG},
        ["edits"],
    ),
    "check": ("Type-check, run the tests and explore for violations.", {}, []),
    "try": ("Try expressions for an open ?HOLE, and show what tells them apart.", {"hole": _TEXT, "options": {"type": "array", "items": _TEXT}}, ["hole", "options"]),
    "idioms": ("List the idioms of library.ifl, or show the named ones.", {"names": {"type": "array", "items": _TEXT}}, []),
    "note": ("Record a question, assumption or decision that no check covers; stale when what it is `about` changes.", {"kind": _TEXT, "text": _TEXT, "about": {"type": "array", "items": _TEXT}}, ["kind", "text"]),
    "release": ("Refuse unless nothing is open, broken or untested; then write the program as Python.", {}, []),
    "diff": ("Semantic diff between revisions (default: the last change).", {"revisions": {"type": "array", "items": _TEXT}}, []),
    "log": ("List revisions.", {}, []),
    "rollback": ("Go back to a revision, as a new one.", {"revision": _TEXT}, ["revision"]),
    "discard": ("Drop the draft.", {}, []),
    "call": ("Call one fn or operation. `args` is a JSON object.", {"name": _TEXT, "args": _TEXT}, ["name"]),
    "run": ("Run scenario steps (a JSON list) and print the final state.", {"steps": _TEXT}, ["steps"]),
}  # fmt: skip


def call_tool(root: str, name: str, given: dict[str, Any]) -> tuple[bool, str]:
    if not isinstance(given, dict):
        return False, "tool arguments must be a JSON object"
    argv = ["-C", root, name]
    for flag in ("at", "since", "change_contracts", "dry_run", "ask"):
        if given.get(flag):
            argv += [f"--{flag.replace('_', '-')}", *([given[flag]] if flag in ("at", "since") else [])]
    argv += [given[key] for key in ("name", "revision", "args", "steps", "topic", "hole", "kind", "text") if key in given]
    for key in ("names", "revisions", "options"):
        argv += given.get(key, [])
    argv += ["--about", *given["about"]] if given.get("about") else []
    return guarded(build().parse_args(argv), given.get("edits", ""))


def serve(root: str) -> None:
    for line in sys.stdin:
        if not line.strip():
            continue
        reply: dict[str, Any] = {"jsonrpc": "2.0", "id": None}
        try:
            request = json.loads(line)
        except (ValueError, RecursionError):
            reply["error"] = {"code": -32700, "message": "not valid JSON"}
            print(json.dumps(reply), flush=True)
            continue
        if not isinstance(request, dict):
            request = {}
        method, params = request.get("method"), request.get("params", {})
        if isinstance(method, str) and "id" not in request:  # notification
            continue
        reply["id"] = request.get("id")
        if not isinstance(method, str):
            reply["error"] = {"code": -32600, "message": "expected a request with a method"}
        elif not isinstance(params, dict) or (method == "tools/call" and not isinstance(params.get("name"), str)):
            reply["error"] = {"code": -32602, "message": "expected an object of parameters and a tool name for tools/call"}
        elif method == "initialize":
            reply["result"] = {
                "protocolVersion": params.get("protocolVersion", "2025-06-18"),
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "ifl", "version": "0"},
            }
        elif method == "tools/list":
            reply["result"] = {
                "tools": [
                    {"name": n, "description": d, "inputSchema": {"type": "object", "properties": p, "required": r}}
                    for n, (d, p, r) in TOOLS.items()
                ]
            }
        elif method == "tools/call" and params.get("name") in TOOLS:
            try:
                # Even argparse's help must stay off the protocol stream.
                with redirect_stdout(sys.stderr):
                    ok, text = call_tool(root, params["name"], params.get("arguments", {}))
            except SystemExit:
                ok, text = False, "bad arguments"
            except (Crash, Undecided, Violation, Exception) as exc:  # noqa: BLE001 - isolate each tool call
                ok, text = False, explain(exc)
            reply["result"] = {"content": [{"type": "text", "text": text}], "isError": not ok}
        elif method == "ping":
            reply["result"] = {}
        else:
            reply["error"] = {"code": -32601, "message": f"unknown method or tool: {method}"}
        print(json.dumps(reply), flush=True)


def main() -> int:
    args = build().parse_args()
    if args.command == "mcp":
        serve(args.root)
        return 0
    needs_input = args.command == "edit" or getattr(args, "steps", "") == "-"
    ok, text = guarded(args, sys.stdin.read() if needs_input else "")
    print(text)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
