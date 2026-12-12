"""The registered questions: a seeded, stratified sample of functions.

Eligible: executed by 2 to 40 test files, body of at least 4 lines, not a dunder method, an id that is unique in the
repository, identical key in three separate coverage recordings, not used in the pilot. Sixteen each of: public
module-level functions, private helpers (leading underscore or nested), and methods. Asked two per request.

  python -m testreach.questions            writes questions/registered.json
"""
from __future__ import annotations

import collections
import json
import random
import re
from pathlib import Path

from . import corpus

ROOT = Path(__file__).resolve().parents[1]
KEY = ROOT / "key" / "key.json"
STABLE = ROOT / "key" / "stable.json"          # ids whose key was identical in three coverage recordings
PILOT = ROOT / "pilot" / "pilot_functions.json"
OUT = ROOT / "questions" / "registered.json"
SEED, PER_KIND, BATCH = 20261212, 16, 2


def kind_of(f: dict) -> str:
    q = f["qualname"]
    if "." in q and q.split(".")[0][:1].isupper():
        return "method"
    return "private" if f["name"].startswith("_") or "." in q else "public"


def candidates(repo: Path) -> list[dict]:
    funcs = json.load(open(KEY))
    seen = collections.Counter(f"{f['file']}::{f['qualname']}" for f in funcs)
    stable = {i for i in json.load(open(STABLE)) if seen[i] == 1}      # a name defined twice in one file is ambiguous
    pilot = set(json.load(open(PILOT))) if PILOT.exists() else set()
    texts: dict[str, str] = {}
    out = []
    for f in funcs:
        fid = f"{f['file']}::{f['qualname']}"
        if not (2 <= len(f["tests"]) <= 40 and f["body_lines"] >= 4) or fid not in stable or fid in pilot:
            continue
        if f["name"].startswith("__") and f["name"].endswith("__"):
            continue
        pat = re.compile(r"\b" + re.escape(f["name"]) + r"\b")
        for t in f["tests"]:
            texts.setdefault(t, (repo / t).read_text(encoding="utf-8"))
        direct = [t for t in f["tests"] if pat.search(texts[t])]       # the test file mentions the function's name
        out.append({"id": fid, "file": f["file"], "qualname": f["qualname"], "name": f["name"], "lineno": f["lineno"],
                    "kind": kind_of(f), "tests": f["tests"], "direct": direct, "indirect": [t for t in f["tests"] if t not in direct]})
    return out


def sample(repo: Path) -> list[dict]:
    rng = random.Random(SEED)
    c = candidates(repo)
    qs = []
    for kind in ("public", "private", "method"):
        pool = sorted((x for x in c if x["kind"] == kind), key=lambda x: x["id"])
        qs += rng.sample(pool, PER_KIND)
    rng.shuffle(qs)
    for i, q in enumerate(qs):
        q["n"] = i + 1
        q["batch"] = i // BATCH
        q["text"] = f"{q['id']}  (defined at line {q['lineno']})"
        q["query"] = f"Which tests execute the function {q['qualname']} defined in {q['file']}? calls to {q['name']}"
    return qs


def load() -> list[dict]:
    return json.load(open(OUT))


if __name__ == "__main__":
    repo = corpus.fetch()
    qs = sample(repo)
    OUT.parent.mkdir(exist_ok=True)
    json.dump(qs, open(OUT, "w"), indent=1)
    c = candidates(repo)
    print(f"eligible functions: {len(c)}; registered: {len(qs)} in {len({q['batch'] for q in qs})} batches of {BATCH}")
    print(f"test files to find: {sum(len(q['tests']) for q in qs)} "
          f"({sum(len(q['direct']) for q in qs)} mention the function's name, {sum(len(q['indirect']) for q in qs)} do not)")
