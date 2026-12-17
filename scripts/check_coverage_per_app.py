"""Fail if any app's test coverage is below a minimum (the spec says >=70% per app).

Usage:
    pytest --cov --cov-report=json
    python scripts/check_coverage_per_app.py coverage.json --min 70

An "app" is a folder directly under apps/ (e.g. apps/audits), or a top-level
folder such as ai/.
"""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import PurePosixPath


def app_name(path: str) -> str:
    parts = PurePosixPath(path.replace("\\", "/")).parts
    if len(parts) >= 3 and parts[0] == "apps":
        return f"apps/{parts[1]}"
    return parts[0]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("coverage_json")
    parser.add_argument("--min", type=float, default=70.0)
    args = parser.parse_args()

    with open(args.coverage_json, encoding="utf-8") as f:
        data = json.load(f)

    statements = defaultdict(int)
    covered = defaultdict(int)
    for path, info in data.get("files", {}).items():
        summary = info["summary"]
        name = app_name(path)
        statements[name] += summary["num_statements"]
        covered[name] += summary["covered_lines"]

    failed = False
    print(f"Coverage per app (minimum {args.min:.0f}%):")
    for name in sorted(statements):
        total = statements[name]
        if total == 0:
            continue  # nothing to measure yet
        pct = 100.0 * covered[name] / total
        ok = pct >= args.min
        failed = failed or not ok
        print(f"  {'OK  ' if ok else 'FAIL'} {name:<28} {pct:5.1f}%  ({covered[name]}/{total})")

    if not statements:
        print("  (no measured files yet)")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
