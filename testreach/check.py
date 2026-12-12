"""Checks used by reproduce.sh.

  python -m testreach.check key <rebuilt key.json>     the rebuilt key must agree with the committed one for every registered function
  python -m testreach.check questions                  the committed questions must be what the seed draws
"""
from __future__ import annotations

import json
import sys

from . import corpus, questions as Q


def check_key(rebuilt_path: str) -> int:
    new = {f"{f['file']}::{f['qualname']}": f["tests"] for f in json.load(open(rebuilt_path))}
    old = {f"{f['file']}::{f['qualname']}": f["tests"] for f in json.load(open(Q.KEY))}
    same_all = sum(1 for k in old if new.get(k) == old[k])
    print(f"all functions: {same_all} of {len(old)} have an identical key in this rebuild "
          f"(functions that vary between recordings were excluded from the questions beforehand)")
    bad = [q["id"] for q in Q.load() if new.get(q["id"]) != q["tests"]]
    print(f"registered functions: {len(Q.load()) - len(bad)} of {len(Q.load())} identical")
    for b in bad:
        print("  differs:", b, "| committed:", old.get(b), "| rebuilt:", new.get(b))
    return 1 if bad else 0


def check_questions() -> int:
    drawn = Q.sample(corpus.fetch())
    same = drawn == Q.load()
    print("registered questions match the seeded draw:", same)
    return 0 if same else 1


if __name__ == "__main__":
    sys.exit(check_key(sys.argv[2]) if sys.argv[1] == "key" else check_questions())
