"""The answer key: which test files execute the body of each function.

Built from a coverage.py database recorded with one context per test
(pytest --cov=networkx --cov-context=test). Nothing here is judged by a person or a model:
a test file is in a function's set if one of its tests ran a line of the function's body.

  python -m testreach.key <coverage db> <networkx checkout> <out.json>      (run with the interpreter that has coverage installed)
"""
from __future__ import annotations

import ast
import collections
import json
import os
import sqlite3
import sys


def build(db: str, root: str, pkg: str = "networkx") -> list[dict]:
    from coverage.numbits import numbits_to_nums
    con = sqlite3.connect(db)
    files = dict(con.execute("select id, path from file"))
    ctx = dict(con.execute("select id, context from context"))
    per_file: dict = collections.defaultdict(lambda: collections.defaultdict(set))

    def rows():
        # line data when branch measurement is off, arc data when it is on (networkx switches it on)
        for file_id, context_id, numbits in con.execute("select file_id, context_id, numbits from line_bits"):
            for ln in numbits_to_nums(numbits):
                yield file_id, context_id, ln
        for file_id, context_id, a, b in con.execute("select file_id, context_id, fromno, tono from arc"):
            if a > 0:
                yield file_id, context_id, a
            if b > 0:
                yield file_id, context_id, b

    for file_id, context_id, ln in rows():
        c = ctx[context_id]
        if not c or "|run" not in c:        # the test body only: not setup or teardown, not import time
            continue
        per_file[file_id][ln].add(c.split("::")[0])

    def is_test(path: str) -> bool:
        return "/tests/" in path or os.path.basename(path).startswith("test_") or os.path.basename(path) == "conftest.py"

    funcs = []
    for fid, path in sorted(files.items(), key=lambda kv: kv[1]):
        rel = os.path.relpath(path, root)
        if is_test(rel) or not rel.startswith(pkg + "/"):
            continue
        tree = ast.parse(open(path, encoding="utf-8").read())
        lines = per_file.get(fid, {})

        def visit(node, prefix):
            for ch in ast.iter_child_nodes(node):
                if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    q = prefix + ch.name
                    body = [n for n in ch.body if not (isinstance(n, ast.Expr) and isinstance(getattr(n, "value", None), ast.Constant)
                                                       and isinstance(n.value.value, str))]       # the docstring is not body
                    if body:
                        lo, hi = body[0].lineno, max(getattr(n, "end_lineno", n.lineno) for n in body)
                        tests = set()
                        for ln in range(lo, hi + 1):
                            tests |= lines.get(ln, set())
                        funcs.append({"file": rel, "qualname": q, "name": ch.name, "lineno": ch.lineno, "body_lines": hi - lo + 1,
                                      "tests": sorted(tests)})
                    visit(ch, q + ".")
                elif isinstance(ch, ast.ClassDef):
                    visit(ch, prefix + ch.name + ".")

        visit(tree, "")
    return funcs


if __name__ == "__main__":
    db, root, out = sys.argv[1:4]
    funcs = build(db, root)
    json.dump(funcs, open(out, "w"), indent=0, sort_keys=True)
    print(f"functions: {len(funcs)} | executed by at least one test: {sum(1 for f in funcs if f['tests'])} | "
          f"test files seen: {len({t for f in funcs for t in f['tests']})}")
