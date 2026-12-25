"""The tool that agents get in the Python arms."""

from __future__ import annotations

import sys
from pathlib import Path

from . import edit, host

sys.modules["host"] = host  # what `from host import Fail` in a program refers to


def main() -> int:
    flag, root, *argv = sys.argv[1:]
    assert flag == "-C"
    return edit.main(Path(root), argv, host.check)


if __name__ == "__main__":
    sys.exit(main())
