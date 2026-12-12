"""Ask about one function, live: the whole repository goes to Savant in a single request.

  python -m testreach.ask "networkx/algorithms/flow/preflowpush.py::preflow_push_impl.gap_heuristic" [take.json]

Prints the token count the API reports, the test files Savant names, and how they compare with the coverage key.
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from pathlib import Path

import httpx

from . import arms, corpus, score
from .questions import KEY, kind_of
from .savant import Limiter


async def main(fid: str) -> None:
    funcs = {f"{f['file']}::{f['qualname']}": f for f in json.load(open(KEY))}
    if fid not in funcs:
        raise SystemExit(f"unknown function id: {fid}")
    f = funcs[fid]
    repo = corpus.fetch()
    import re
    pat = re.compile(r"\b" + re.escape(f["name"]) + r"\b")
    direct = [t for t in f["tests"] if pat.search((repo / t).read_text(encoding="utf-8"))]
    q = {"id": fid, "n": 1, "name": f["name"], "kind": kind_of(f), "text": f"{fid}  (defined at line {f['lineno']})", "tests": f["tests"], "direct": direct,
         "indirect": [t for t in f["tests"] if t not in direct]}
    task = corpus.task()
    print(f"corpus: networkx 3.4.2, {len(task.units)} files, {len(task.full_text):,} characters, sent whole in one request")
    print(f"question: which test files execute {fid}?")
    t0 = time.time()
    out = Path(tempfile.mkdtemp()) / "ask.jsonl"
    async with httpx.AsyncClient() as client:
        rec = await arms.run_full(client, Limiter(), task, [q], out, asyncio.Lock(), {"run": "ask", "batch": 0})
    if not rec["ok"]:
        raise SystemExit(f"request failed: {[a['status'] for a in rec['attempts']]}")
    u = rec["usage"]
    got = score.answers(rec, [q]).get(fid, set())
    key = set(f["tests"])
    print(f"\nprompt tokens: {u['prompt_tokens']:,}   output tokens: {u['completion_tokens']:,}   seconds at the API: {rec['latency_s']:.0f}"
          f"   (wall clock, with the local queue: {time.time() - t0:.0f})")
    print(f"\nSavant named {len(got)} test files; coverage says {len(key)} execute the function\n")
    for t in sorted(got | key):
        mark = "hit   " if t in got and t in key else ("missed" if t in key else "wrong ")
        how = "" if t not in key else ("  (names the function)" if t in direct else "  (never names it)")
        print(f"  {mark}  {t}{how}")
    s = score.score_one(q, got)
    print(f"\nprecision {s['precision']:.0%}   recall {s['recall']:.0%}   F1 {s['f1']:.2f}")
    if len(sys.argv) > 2:                      # keep the run as data (used by the demo video, so that it shows a real run)
        json.dump({"function": fid, "kind": q["kind"], "files": len(task.units), "characters": len(task.full_text),
                   "id": rec["id"], "ts": rec["ts"], "usage": u, "latency_s": rec["latency_s"], "wall_s": round(time.time() - t0, 1),
                   "named": sorted(got), "key": sorted(key), "direct": sorted(direct), "score": s}, open(sys.argv[2], "w"), indent=1)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
