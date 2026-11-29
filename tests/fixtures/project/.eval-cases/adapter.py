"""Fixture adapter: prints the JSON case files of this fake project as case rows."""
import json
import sys
from pathlib import Path


def rows(folder, staged):
    for path in sorted(Path(folder).glob("*.json")):
        case = json.loads(path.read_text(encoding="utf-8"))
        yield {
            "id": case["id"],
            "path": str(path),
            "input": case["report"],
            "expected": case["expected_note"],
            "input_fields": {"model": case["model"]},
            "expected_fields": {"status": case["status"]},
            "category": case["category"],
            "staged": staged,
        }


command = sys.argv[1] if len(sys.argv) > 1 else ""
# Paths are relative to the project root, which is the working directory.
staged_rows = list(rows(".eval-cases/staging/cases", True))
if command == "export":
    for row in list(rows("cases", False)) + staged_rows:
        print(json.dumps(row))
elif command != "check":
    sys.exit("usage: adapter.py export|check")
