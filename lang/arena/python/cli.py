"""The tool that agents get in the Python arms."""

from __future__ import annotations

import sys
from pathlib import Path

from . import edit, host
from .variants import unsettled

sys.modules["host"] = host  # what `from host import Fail` in a program refers to


def check(root: str | Path) -> tuple[bool, str]:
    ok, report = host.check(root)
    return ok, report + (unsettled(Path(root)) if ok else "")


def main() -> int:
    flag, root, *argv = sys.argv[1:]
    assert flag == "-C"
    return edit.main(Path(root), argv, check)


if __name__ == "__main__":
    sys.exit(main())
