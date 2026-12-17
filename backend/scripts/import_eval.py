#!/usr/bin/env python
"""Import an eval report JSON file into the configured database."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from app.evals.runner import persist_report  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Import an eval report into Relay.")
    parser.add_argument("--file", required=True, help="Path to an eval report JSON file")
    args = parser.parse_args(argv)
    path = Path(args.file)
    if not path.exists():
        print(f"Report file not found: {path}", file=sys.stderr)
        return 2
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"Invalid report JSON: {exc}", file=sys.stderr)
        return 2
    run_id = persist_report(report)
    print(json.dumps({"imported": run_id, "name": report.get("name"), "model": report.get("model"), "total_cases": report.get("total_cases")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
