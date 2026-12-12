"""Runs the Savant depth probe and appends one JSON line per request.

  python run_probe.py calibrate                       # measure characters per token on this key
  python run_probe.py run --sizes 500000,1000000,2000000,3500000 --runs 5

Resumable: a (size, run, task, effort) that already has a successful line is skipped.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import httpx

from savant import MODEL, Limiter, chat
from score import grade
from natural import SCHEMAS_N, SYSTEM_N, build_world_natural, grade_natural, user_message_natural
from world import SCHEMAS, SYSTEM, build_world, user_message

HERE = Path(__file__).resolve().parent
RES = HERE / "results"
TASKS = ["T1", "T2", "T3", "T4", "T5"]
MAX_TOKENS = 48_000

# Two haystacks share one runner: look-alike synthetic records, and real statutory text.
WORLDS = {
    "synthetic": {"tasks": TASKS, "schemas": SCHEMAS, "system": SYSTEM, "message": user_message, "grade": grade,
                  "cal": "calibration.json", "prefix": ""},
    "natural": {"tasks": ["N1", "N2", "N3", "N4"], "schemas": SCHEMAS_N, "system": SYSTEM_N, "message": user_message_natural,
                "grade": grade_natural, "cal": "calibration_natural.json", "prefix": "N-"},
}


def load_calibration(kind: str = "synthetic") -> dict:
    return json.loads((RES / WORLDS[kind]["cal"]).read_text())


def seed_for(target: int, run: int) -> int:
    return (target // 1000) * 100 + run


def done_keys(path: Path) -> set:
    keys = set()
    if path.exists():
        for line in path.read_text().splitlines():
            try:
                r = json.loads(line)
            except Exception:
                continue
            if r.get("ok"):
                keys.add(r["key"])
    return keys


async def one_request(client, limiter, world, task, effort, unit, out_path, lock, W=None) -> dict:
    W = W or WORLDS["synthetic"]
    payload = {
        "messages": [{"role": "system", "content": W["system"]}, {"role": "user", "content": W["message"](world, task)}],
        "max_tokens": MAX_TOKENS,
        "reasoning_effort": effort,
        "response_format": W["schemas"][task],
        "prompt_cache_key": f"probe-{world.sha256[:24]}",
        "metadata": {"probe": "depth", "task": task, "run": str(unit["run"]), "target_tokens": str(unit["target_tokens"])},
    }
    t0 = time.time()
    res = await chat(client, limiter, payload, unit["est_tokens"])
    fin = res["final"]
    rec = {
        "key": f'{W["prefix"]}{unit["target_tokens"]}-{unit["run"]}-{task}-{effort}',
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t0)),
        "model": MODEL, "task": task, "effort": effort, "max_tokens": MAX_TOKENS, "unit": unit,
        "body_bytes": res["body_bytes"], "attempts": res["attempts"], "ok": fin is not None,
        "wall_s": round(time.time() - t0, 2),
    }
    if fin is not None:
        g = W["grade"](task, world.key[task], fin["content"])
        rec.update({
            "id": fin["id"], "usage": fin["usage"], "finish_reason": fin["finish_reason"],
            "ttfb_s": fin["ttfb_s"], "t_first_reasoning_s": fin["t_first_reasoning_s"],
            "t_first_content_s": fin["t_first_content_s"], "latency_s": fin["latency_s"],
            "content": fin["content"], "reasoning_chars": len(fin["reasoning"]), "grade": g,
        })
        rec["reasoning_head"] = fin["reasoning"][:60]  # Savant returns reasoning as an opaque blob; keep proof of that
    async with lock:
        with out_path.open("a") as f:
            f.write(json.dumps(rec) + "\n")
    u = rec.get("usage") or {}
    print(f'[{time.strftime("%H:%M:%S")}] {rec["key"]:<26} ok={rec["ok"]} '
          f'prompt={u.get("prompt_tokens")} cached={(u.get("prompt_tokens_details") or {}).get("cached_tokens")} '
          f'out={u.get("completion_tokens")} lat={rec.get("latency_s")}s '
          f'score={(rec.get("grade") or {}).get("primary")} attempts={[a["status"] for a in rec["attempts"]]}', flush=True)
    return rec


async def run_unit(client, limiter, target, run, tasks, effort, cal, out_path, lock, done, sem, kind="synthetic") -> None:
    W = WORLDS[kind]
    todo = [t for t in tasks if f'{W["prefix"]}{target}-{run}-{t}-{effort}' not in done]
    if not todo:
        return
    async with sem:
        if kind == "natural":
            world = await asyncio.to_thread(build_world_natural, target, seed_for(target, run), cal["chars_per_token"])
            n_staff = world.n_staff
        else:
            n_staff = max(400, round(target * cal["chars_per_token"] / cal["chars_per_record"]))
            world = await asyncio.to_thread(build_world, n_staff, seed_for(target, run))
        est = int(len(world.text) / cal["chars_per_token"]) + 2000
        unit = {"world": kind, "target_tokens": target, "run": run, "seed": world.seed, "n_staff": n_staff, "n_records": world.n_records,
                "corpus_sha256": world.sha256, "corpus_chars": len(world.text), "est_tokens": est}
        # first task alone (cold cache), the rest together (the limiter decides how many fit)
        await one_request(client, limiter, world, todo[0], effort, unit, out_path, lock, W)
        await asyncio.gather(*[one_request(client, limiter, world, t, effort, unit, out_path, lock, W) for t in todo[1:]])


async def main_run(args) -> None:
    cal = load_calibration(args.world)
    sizes = [int(x) for x in args.sizes.split(",")]
    tasks = args.tasks.split(",") if args.tasks else WORLDS[args.world]["tasks"]
    out_path = RES / "raw" / args.out
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = done_keys(out_path)
    limiter = Limiter()
    lock, sem = asyncio.Lock(), asyncio.Semaphore(args.units)
    async with httpx.AsyncClient(http2=False, limits=httpx.Limits(max_connections=20)) as client:
        jobs = [run_unit(client, limiter, s, r, tasks, args.effort, cal, out_path, lock, done, sem, args.world)
                for r in range(args.first_run, args.runs) for s in sizes]
        await asyncio.gather(*jobs)


async def main_calibrate(args) -> None:
    """One small request; characters per token comes from the API's own usage.prompt_tokens."""
    W = WORLDS[args.world]
    t0 = W["tasks"][0]
    world = build_world_natural(150_000, 1, 4.0) if args.world == "natural" else build_world(args.n, 1)
    payload = {"messages": [{"role": "system", "content": W["system"]}, {"role": "user", "content": W["message"](world, t0)}],
               "max_tokens": MAX_TOKENS, "reasoning_effort": "low", "response_format": W["schemas"][t0]}
    async with httpx.AsyncClient() as client:
        res = await chat(client, Limiter(), payload, 200_000, max_attempts=2)
    fin = res["final"]
    if fin is None:
        print(json.dumps(res["attempts"], indent=1))
        sys.exit("calibration request failed")
    chars = len(W["system"]) + len(W["message"](world, t0))
    pt = fin["usage"]["prompt_tokens"]
    cal = {"model": MODEL, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "n_staff": args.n,
           "prompt_chars": chars, "prompt_tokens": pt, "chars_per_token": round(chars / pt, 4),
           "chars_per_record": round(len(world.text) / world.n_records, 2), "usage": fin["usage"]}
    RES.mkdir(parents=True, exist_ok=True)
    (RES / W["cal"]).write_text(json.dumps(cal, indent=1))
    g = W["grade"](t0, world.key[t0], fin["content"])
    print(json.dumps(cal, indent=1))
    print("latency_s", fin["latency_s"], "ttfb", fin["ttfb_s"], "first_content", fin["t_first_content_s"],
          "finish", fin["finish_reason"], t0, "accuracy", g["primary"], "parsed", g["parsed"])
    print("content head:", fin["content"][:300])


if __name__ == "__main__":
    if "SUBQ_API_KEY" not in os.environ:
        sys.exit("SUBQ_API_KEY is not set")
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("calibrate")
    c.add_argument("--n", type=int, default=1500)
    c.add_argument("--world", default="synthetic", choices=list(WORLDS))
    r = sub.add_parser("run")
    r.add_argument("--sizes", default="500000,1000000,2000000,3500000")
    r.add_argument("--runs", type=int, default=5)
    r.add_argument("--tasks", default="")
    r.add_argument("--world", default="synthetic", choices=list(WORLDS))
    r.add_argument("--first-run", type=int, default=0, dest="first_run")
    r.add_argument("--effort", default="high")
    r.add_argument("--units", type=int, default=2, help="archives held in memory at once")
    r.add_argument("--out", default="probe.jsonl")
    a = ap.parse_args()
    asyncio.run(main_calibrate(a) if a.cmd == "calibrate" else main_run(a))
