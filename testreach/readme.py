"""Keeps the table at the top of README.md identical to the one the scorer writes.

  python -m testreach.readme            copies the headline table from results/table.md into README.md
  python -m testreach.readme --check    fails if README.md shows anything else
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START, END = "<!-- table:start (written by testreach.readme from results/table.md) -->", "<!-- table:end -->"


def headline() -> str:
    lines = (ROOT / "results" / "table.md").read_text().splitlines()
    cut = next(i for i, x in enumerate(lines) if x.startswith("### "))
    return "\n".join(lines[:cut]).strip()


def main() -> int:
    readme = ROOT / "README.md"
    text = readme.read_text()
    a, b = text.index(START) + len(START), text.index(END)
    want = "\n" + headline() + "\n"
    if "--check" in sys.argv:
        ok = text[a:b] == want
        print("the table in README.md is the table in results/table.md:", ok)
        return 0 if ok else 1
    readme.write_text(text[:a] + want + text[b:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
