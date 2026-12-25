"""Tables of RESULTS.md from results.jsonl."""
import json
from collections import Counter
from pathlib import Path

rows = [json.loads(line) for line in (Path(__file__).parent / "results.jsonl").read_text().splitlines()]
usable = [r for r in rows if "error" not in r]
print(len(rows), "programs,", len(usable), "explored; not explored:", Counter(r["error"][:60] for r in rows if "error" in r))
for start in ("own", "judge"):
    seen = [r for r in usable if start in r]
    said = [r for r in seen if r[start]["violation"]]
    print(f"\nfrom the {start} start: {len(seen)} programs, {sum(not r['correct'] for r in seen)} of them wrong; reported {len(said)}, of which wrong {sum(not r['correct'] for r in said)}")
    for r in said:
        print("  ", "wrong" if not r["correct"] else "RIGHT", r["run"], r["language"], "|", r[start]["violation"], "|", r[start]["trace"][-1])
