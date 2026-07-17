# -*- coding: utf-8 -*-
"""Regenerate the golden valuation snapshot.

    python tests/tools/refresh_golden.py

Only run this when you *intend* to change the valuation model — the whole
point of the golden file is that it fails when the maths moves. Read the diff
before committing it: every changed number is a change in what the app tells
users. Refreshing it to make a red test go green defeats the test.
"""

from __future__ import annotations

import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from tests.support import FIXTURES, build_snapshot, dumps  # noqa: E402

GOLDEN = FIXTURES / "valuation_golden.json"


def main() -> None:
    snapshot = build_snapshot()
    previous = GOLDEN.read_text(encoding="utf-8") if GOLDEN.exists() else None
    current = dumps(snapshot)
    GOLDEN.write_text(current, encoding="utf-8", newline="\n")

    print(f"wrote {GOLDEN.relative_to(pathlib.Path.cwd())}  ({len(current) / 1024:.1f} KB)")
    if previous is None:
        print("  (created)")
    elif previous == current:
        print("  unchanged — the model produces identical numbers")
    else:
        print("  CHANGED — review the diff; the model now says something different")
    for key, value in snapshot["evaluations"].items():
        print(f"  {key:22s} practical_mean={value['practical_mean']:9.4f} "
              f"{value['confidence']:13s} {value['verdict']}")


if __name__ == "__main__":
    main()
