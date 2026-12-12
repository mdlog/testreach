"""Runs one arm on the registered questions and appends every request to results/raw/<arm>.jsonl.

  python -m testreach.run full          the whole repository in each request, two functions per request
  python -m testreach.run rag           retrieval into a window of at most 128K tokens, one function per request
  python -m testreach.run mapreduce     map-reduce over ~100K windows, two functions per request
  python -m testreach.run mapreduce8    the same, eight functions per request
  python -m testreach.run closed        no source at all, two functions per request
  python -m testreach.run full8         the whole repository, eight functions per request (shown for comparison only)
  python -m testreach.run agent         search agent, at most 128K tokens per request, one function per episode (addendum)

Three runs each by default (--runs). Needs SUBQ_API_KEY. Safe to stop and start again: finished requests are not repeated.
"""
from __future__ import annotations

import argparse
import asyncio
import collections
import json
from pathlib import Path

import httpx

from . import agent, arms, corpus, questions as Q
from .savant import Limiter

ROOT = Path(__file__).resolve().parents[1]


def done_records(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [r for r in map(json.loads, path.read_text().splitlines()) if r.get("ok")]


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("arm", choices=["full", "rag", "mapreduce", "mapreduce8", "closed", "full8", "agent"])
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--effort", default="high")
    ap.add_argument("--out", default=str(ROOT / "results" / "raw"))
    ap.add_argument("--questions", default=str(Q.OUT))
    a = ap.parse_args()
    qs = json.load(open(a.questions))
    task = corpus.task()
    out = Path(a.out) / f"{a.arm}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    per = 4 if a.arm.endswith("8") else 1          # the "8" arms put four consecutive pairs in one request
    kind = a.arm.rstrip("8")
    batches = collections.defaultdict(list)
    for q in qs:
        batches[q["batch"] // per].append(q)
    prior = done_records(out)
    lock, limiter = asyncio.Lock(), Limiter()
    print(f"{task.name}: {len(task.units)} files, {len(task.full_text):,} characters; {len(qs)} functions in {len(batches)} batches; "
          f"arm {a.arm}, {a.runs} runs, {len(prior)} finished requests on file", flush=True)

    def log(r: dict, what: str) -> None:
        u = r.get("usage") or {}
        print(f"  {what}: ok={r['ok']} prompt={u.get('prompt_tokens')} cached={(u.get('prompt_tokens_details') or {}).get('cached_tokens')} "
              f"out={u.get('completion_tokens')} latency={r.get('latency_s')} statuses={[x['status'] for x in r['attempts']]}", flush=True)

    async with httpx.AsyncClient(limits=httpx.Limits(max_connections=20)) as client:
        if kind in ("full", "closed"):
            fn = arms.run_full if kind == "full" else arms.run_closed
            have = {(r["run"], r["batch"]) for r in prior}
            sem = asyncio.Semaphore(2 if kind == "full" else 6)

            async def one(run: int, b: int) -> None:
                async with sem:
                    log(await fn(client, limiter, task, batches[b], out, lock, {"run": run, "batch": b}, a.effort), f"run {run} batch {b}")

            todo = [(run, b) for run in range(a.runs) for b in sorted(batches) if (run, b) not in have]
            if todo and kind == "full":             # the first request alone, so that the others find the corpus cached
                await one(*todo.pop(0))
            await asyncio.gather(*[one(run, b) for run, b in todo])
        elif kind == "agent":
            repo = agent.Repo(task)
            have = {(r["run"], r["questions"][0]) for r in prior if r["arm"] == "episode"}
            sem = asyncio.Semaphore(6)

            async def one(run: int, q: dict) -> None:
                async with sem:
                    ep = await agent.run_agent(client, limiter, task, repo, q, out, lock, {"run": run, "batch": q.get("batch")}, a.effort)
                    print(f"  run {run} {q['id']}: {ep['ended']} after {ep['steps']} steps, {len(ep['actions'])} actions", flush=True)

            await asyncio.gather(*[one(run, q) for run in range(a.runs) for q in qs if (run, q["id"]) not in have])
        elif kind == "rag":
            index = arms.Index(task, ROOT / ".cache" / "index")
            rfile = ROOT / "results" / "retrieval.json"
            ranked = json.load(open(rfile)) if rfile.exists() else {}
            for q in qs:                             # retrieval has no randomness: computed once, reused by every run
                if q["id"] not in ranked:
                    ranked[q["id"]] = index.retrieve(q["query"])
                    json.dump(ranked, open(rfile, "w"))
            have = {(r["run"], r["questions"][0]) for r in prior}
            sem = asyncio.Semaphore(6)

            async def one(run: int, q: dict) -> None:
                async with sem:
                    log(await arms.run_rag(client, limiter, task, index, q, out, lock, {"run": run, "batch": q["batch"]}, a.effort,
                                           ranked=ranked[q["id"]]), f"run {run} {q['id']}")

            await asyncio.gather(*[one(run, q) for run in range(a.runs) for q in qs if (run, q["id"]) not in have])
        else:
            have = {(r["run"], r["batch"]) for r in prior if r["arm"] == "reduce"}
            maps = collections.defaultdict(dict)
            for r in prior:
                if r["arm"] == "map":
                    maps[(r["run"], r["batch"])][r["part"]] = r
            sem = asyncio.Semaphore(2)

            async def one(run: int, b: int) -> None:
                async with sem:
                    log(await arms.run_mapreduce(client, limiter, task, batches[b], out, lock, {"run": run, "batch": b}, a.effort,
                                                 done_maps=maps.get((run, b))), f"run {run} batch {b} (answer from notes)")

            await asyncio.gather(*[one(run, b) for run in range(a.runs) for b in sorted(batches) if (run, b) not in have])


if __name__ == "__main__":
    asyncio.run(main())
