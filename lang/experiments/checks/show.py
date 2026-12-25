"""python3 show.py ID: the task, what is wrong with the program, and what the change did to it."""
import json
import sys
from pathlib import Path

about = json.loads(Path("programs/index.json").read_text())[sys.argv[1]]
print("The change that was asked for:\n" + about["task_text"])
if about["wrong"]:
    print("\nWhat is wrong with the program now:\n" + "\n".join("- " + c for c in about["complaint"]))
else:
    print("\nNothing is known to be wrong with this program.")
if about.get("line"):
    print("\nThe mistake: " + about["line"])
print("\nThe program after the change:\n" + about["source"])
