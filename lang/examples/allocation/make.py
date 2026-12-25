"""Build the bill-splitting program the way an agent would, step by step.

Shows an unfinished program that runs, a choice between candidate decisions, a
change refused with a counterexample, its repair, and what a newcomer is told.
Run from `lang/`: python3 examples/allocation/make.py [DIRECTORY]
"""

import shutil
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[1]))
from ifl.__main__ import build, guarded  # noqa: E402

UNFINISHED = """\
intent equal shares, with the number of extra cents still to be decided
add
  record Share { id: text, cents: int }
  # Equal shares by id. What does not divide goes, one cent each, to the first ids.
  fn share_out(total: int, ids: [text]) -> [Share] {
    let left = total % len(ids)
    let extra = slice([i for i in ids by i], 0, ?how_many)
    return [Share { id: i, cents: total / len(ids) + (if i in extra then 1 else 0) } for i in ids by i]
  }
"""
DECIDED = "intent the leftover cents go to the first ids\nfill how_many left\n"
FLOOR_ONLY = """\
intent shares in proportion to weights
add
  record Claim { id: text, weight: int }
  # Shares in proportion to weights.
  fn by_weight(total: int, claims: [Claim]) -> [Share] {
    let weights = sum(c.weight for c in claims)
    return [Share { id: c.id, cents: total * c.weight / weights } for c in claims by c.id]
  }
  law weights_lose_nothing(total: int, claims: [Claim])
    where total >= 0 and claims != [] and (all c in claims: c.weight > 0) and len(distinct([c.id for c in claims])) == len(claims):
    sum(s.cents for s in by_weight(total, claims)) == total
keep equal_weights_are_equal_shares(total: int, ids: [text]) where total >= 0 and ids != [] and len(distinct(ids)) == len(ids):
  by_weight(total, [Claim { id: i, weight: 1 } for i in ids]) == old.share_out(total, ids)
"""
REPAIR = """\
intent leftover cents by descending remainder, then id
replace by_weight
  fn by_weight(total: int, claims: [Claim]) -> [Share] {
    let weights = sum(c.weight for c in claims)
    let left = total - sum(total * c.weight / weights for c in claims)
    let extra = slice([c.id for c in claims by total * c.weight % weights desc, c.id], 0, left)
    return [Share { id: c.id, cents: total * c.weight / weights + (if c.id in extra then 1 else 0) } for c in claims by c.id]
  }
"""
FIVE = '{"total": 5, "claims": [{"id": "C", "weight": 3}, {"id": "A", "weight": 1}, {"id": "B", "weight": 2}]}'
STEPS = [
    ("An unfinished program is committed: nothing in it is wrong, and one decision is open.", ["edit"], UNFINISHED, True),
    ("It runs as far as it can and says what is left.", ["call", "share_out", '{"total": 5, "ids": ["C", "A", "B"]}'], "", False),
    ("Candidate decisions, tried against the rules.", ["try", "how_many", "left", "1", "min(left, 2)"], "", True),
    ("It cannot be released like this.", ["release"], "", False),
    ("The decision is made.", ["edit"], DECIDED, True),
    ("New requirement: weights. Rounding down alone loses cents, and the change is refused.", ["edit"], FLOOR_ONLY, False),
    ("What a newcomer is told, without having seen any of this.", ["status"], "", False),
    ("The repair goes on from the draft and passes.", ["edit"], REPAIR, True),
    ("Five cents, weights 1, 2, 3.", ["call", "by_weight", FIVE], "", True),
    ("Now it can be released.", ["release"], "", True),
]


def make(root: Path, say=print) -> None:
    for name in ("requirements.ifl", "tests.json"):
        shutil.copy(HERE / name, root)
    for text, command, stdin, expected in STEPS:
        ok, out = guarded(build().parse_args(["-C", str(root), *command]), stdin)
        say(f"\n## {text}\n$ ifl {' '.join(command)}\n" + "".join(f"  {line}\n" for line in stdin.splitlines()) + out)
        if ok != expected:
            raise SystemExit(f"expected {'success' if expected else 'refusal'}")


if __name__ == "__main__":
    make(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp()))
