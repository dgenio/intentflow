"""The commands that we ask a stranger to run do what the text beside them says."""

import re
import subprocess
from pathlib import Path

import pytest

LANG = Path(__file__).resolve().parents[1]
TOUR = (LANG / "EVALUATE.md").read_text().partition("## Five minutes")[2].partition("## If you have longer")[0]
BLOCKS = re.findall(r"^```\n(.*?)^```", TOUR, re.S | re.M)
SHOWS = [
    ["VIOLATED", "refund"],
    ["7 of 12", "2224"],
    ["VIOLATED charged_at_most_once", "tried and refused"],
    ["2 runs judged again, 2 with the published verdict"],
]


def test_every_block_is_covered():
    assert len(BLOCKS) == len(SHOWS)


@pytest.mark.parametrize("block, shows", list(zip(BLOCKS, SHOWS)))
def test_tour(block, shows, tmp_path):
    script = block.replace("/tmp/ledger", str(tmp_path / "ledger"))
    done = subprocess.run(["bash", "-c", script], cwd=LANG, capture_output=True, text=True)
    assert "Traceback" not in done.stderr
    for text in shows:
        assert text in done.stdout, done.stdout[-3000:]
