"""Thin Savant client: one streamed Chat Completions call, everything timed and kept.

No SDK on purpose. The probe needs the raw facts of each attempt: HTTP status,
the error body of a refusal, time to first byte, the usage object as returned.
"""
from __future__ import annotations

import asyncio
import fcntl
import json
import os
import random
import time
import uuid
from pathlib import Path

import httpx

BASE = "https://api.subq.ai/v1"
SHORT = 200_000            # requests up to this many tokens count as short for queueing
MODEL = "subq-savant-1.4"  # versioned id: the -latest alias does not use this model's own rate-limit pool


class Limiter:
    """Keeps requests inside the documented org limits (input tokens per minute,
    input tokens in flight, concurrent requests). Minute windows follow the wall
    clock because the API resets at the start of each minute.

    The budget is shared by every process on this machine through a small state
    file, so two programs running at once cannot push each other into 429s.
    Waiting requests are served oldest first. A newer request may go ahead of an
    older one that cannot start now, but only while the older one has waited less
    than ten minutes or would still fit next to it."""

    STATE = Path(os.environ.get("SUBQ_LIMITER_STATE", str(Path.home() / ".cache" / "subq-limiter.json")))

    def __init__(self, per_minute: int = 4_700_000, in_flight: int = 4_700_000, max_conc: int = 8):
        self.per_minute, self.in_flight_cap, self.max_conc = per_minute, in_flight, max_conc
        self.STATE.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _alive(pid: int) -> bool:
        try:
            os.kill(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True

    def _txn(self, fn):
        with open(self.STATE, "a+") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            raw = f.read()
            try:
                st = json.loads(raw) if raw.strip() else {}
            except json.JSONDecodeError:
                st = {}
            st.setdefault("minute", -1), st.setdefault("used", 0), st.setdefault("flights", {}), st.setdefault("waiting", {})
            now = time.time()
            if st["minute"] != int(now // 60):
                st["minute"], st["used"] = int(now // 60), 0
            for k in ("flights", "waiting"):  # entries are [tokens, since, pid]; drop those of dead processes
                st[k] = {i: v for i, v in st[k].items() if now - v[1] < 7200 and self._alive(v[2])}
            out = fn(st, now)
            f.seek(0)
            f.truncate()
            f.write(json.dumps(st))
            f.flush()
            return out

    def _fits(self, st: dict, tokens: int) -> bool:
        return (st["used"] + tokens <= self.per_minute and len(st["flights"]) < self.max_conc
                and sum(v[0] for v in st["flights"].values()) + tokens <= self.in_flight_cap)

    async def acquire(self, tokens: int) -> str:
        fid = uuid.uuid4().hex

        def attempt(st: dict, now: float) -> bool:
            st["waiting"].setdefault(fid, [tokens, now, os.getpid()])
            flying = sum(v[0] for v in st["flights"].values())
            short = sum(v[0] for v in st["flights"].values() if v[0] <= SHORT)
            held_back: list[tuple[int, float]] = []  # older requests that cannot start now: (tokens, waiting since)
            for i, v in sorted(st["waiting"].items(), key=lambda kv: kv[1][1]):
                # going ahead of an older request is allowed while that request is still fresh (under 10 minutes),
                # or when it could still start next to this one, or when this is a short request and the short
                # requests in flight together still leave room for it; otherwise the older request is strictly first
                ok = self._fits(st, v[0]) and all(now - since < 600 or flying + v[0] + h <= self.in_flight_cap
                                                  or (v[0] <= SHORT and short + v[0] + h <= self.in_flight_cap)
                                                  for h, since in held_back)
                if i == fid:
                    if ok:
                        del st["waiting"][fid]
                        st["used"] += tokens
                        st["flights"][fid] = [tokens, now, os.getpid()]
                    return ok
                if ok:
                    return False  # an older request can start now; it goes first
                held_back.append((v[0], v[1]))
            return False

        while not self._txn(attempt):
            await asyncio.sleep(1.5)
        return fid

    async def release(self, fid: str) -> None:
        self._txn(lambda st, now: st["flights"].pop(fid, None))


async def _one_attempt(client: httpx.AsyncClient, payload_bytes: bytes, read_timeout: float) -> dict:
    t0 = time.time()
    a: dict = {"t_start": t0, "status": None, "error_body": None, "exception": None, "done": False,
               "ttfb_s": None, "t_first_reasoning_s": None, "t_first_content_s": None, "latency_s": None,
               "usage": None, "finish_reason": None, "id": None, "content": "", "reasoning": ""}
    headers = {"Authorization": f"Bearer {os.environ['SUBQ_API_KEY']}", "Content-Type": "application/json"}
    try:
        async with client.stream("POST", f"{BASE}/chat/completions", headers=headers, content=payload_bytes,
                                 timeout=httpx.Timeout(connect=60, read=read_timeout, write=900, pool=60)) as r:
            a["status"] = r.status_code
            a["ttfb_s"] = round(time.time() - t0, 3)
            if r.status_code != 200:
                a["error_body"] = (await r.aread()).decode("utf-8", "replace")[:4000]
                return a
            content, reasoning = [], []
            async for line in r.aiter_lines():
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    a["done"] = True
                    break
                try:
                    obj = json.loads(data)
                except json.JSONDecodeError:
                    continue
                if obj.get("error"):
                    a["error_body"] = json.dumps(obj["error"])[:4000]
                if obj.get("id"):
                    a["id"] = obj["id"]
                if obj.get("usage"):
                    a["usage"] = obj["usage"]
                for ch in obj.get("choices") or []:
                    d = ch.get("delta") or {}
                    if d.get("reasoning"):
                        if a["t_first_reasoning_s"] is None:
                            a["t_first_reasoning_s"] = round(time.time() - t0, 3)
                        reasoning.append(d["reasoning"])
                    if d.get("content"):
                        if a["t_first_content_s"] is None:
                            a["t_first_content_s"] = round(time.time() - t0, 3)
                        content.append(d["content"])
                    if ch.get("finish_reason"):
                        a["finish_reason"] = ch["finish_reason"]
            a["content"], a["reasoning"] = "".join(content), "".join(reasoning)
    except Exception as e:  # network errors, timeouts, truncated streams
        a["exception"] = f"{type(e).__name__}: {e}"[:500]
    a["latency_s"] = round(time.time() - t0, 3)
    return a


async def chat(client: httpx.AsyncClient, limiter: Limiter, payload: dict, est_tokens: int, *,
               read_timeout: float = 2400, max_attempts: int = 8) -> dict:
    """Runs one request with retries. Returns {"attempts": [...], "final": attempt-or-None}.
    A refusal (429 and friends) is recorded with its body, never hidden."""
    payload = dict(payload, model=MODEL, stream=True, stream_options={"include_usage": True})
    body = json.dumps(payload).encode()
    attempts: list[dict] = []
    for k in range(max_attempts):
        fid = await limiter.acquire(est_tokens)
        try:
            a = await _one_attempt(client, body, read_timeout)
        finally:
            await limiter.release(fid)
        ok = a["status"] == 200 and a["done"] and not a["exception"] and not a["error_body"]
        attempts.append({kk: vv for kk, vv in a.items() if kk not in ("content", "reasoning")} | {"ok": ok})
        if ok:
            return {"attempts": attempts, "final": a, "body_bytes": len(body)}
        st = a["status"]
        if st in (400, 401, 402, 403, 404, 413, 422):
            break  # not retryable
        if st == 429:
            wait = 60 - (time.time() % 60) + random.uniform(3, 15)  # next minute window, plus jitter
        else:
            wait = min(600, 30 * 2 ** k) + random.uniform(0, 10)
        await asyncio.sleep(wait)
    return {"attempts": attempts, "final": None, "body_bytes": len(body)}
