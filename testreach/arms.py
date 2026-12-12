"""Three ways to put the same questions to the same reader (Savant).

  full       the whole corpus in one request
  rag        keyword + embedding retrieval, fused, reranked, packed into a window of at most 128K tokens
  mapreduce  the corpus cut into windows of about 100K tokens; one request per window collects notes,
             one more request answers from the notes alone

A task supplies: units (id, title, text), the instruction text, the questions, and a JSON schema for the answer.
Every request is written to a JSONL file as it was sent and as it came back (usage object verbatim).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

import httpx
import numpy as np

from .savant import MODEL, Limiter, chat

WINDOW_LIMIT = 128_000      # hard ceiling for the short-context arms, checked against usage.prompt_tokens
RAG_BUDGET = 112_000        # estimated tokens of retrieved text (leaves room for instructions and estimate error)
MAP_BUDGET = 100_000
MAX_TOKENS = 48_000
THREADS = int(os.environ.get("RETRIEVAL_THREADS", "6"))   # CPU threads for the embedding and reranking models
_ONE_AT_A_TIME = threading.Lock()


@dataclass
class Unit:
    id: str
    title: str
    text: str


@dataclass
class Task:
    name: str
    system: str
    units: list[Unit]
    instruction: str                      # what to do, shown before the questions
    schema: dict                          # response_format json_schema
    chars_per_token: float
    header: str = ""                      # one line placed before the corpus
    _full: str = field(default="", repr=False)

    def render(self, units: list[Unit]) -> str:
        return "\n".join(f"=== {u.title} ===\n{u.text}\n" for u in units)

    @property
    def full_text(self) -> str:
        if not self._full:
            self._full = self.render(self.units)
        return self._full

    def est(self, text: str) -> int:
        return int(len(text) / self.chars_per_token * 1.03) + 300

    def ask(self, questions: list[dict]) -> str:
        return self.instruction + "\n\n" + "\n".join(f"{q['n']}. {q['text']}" for q in questions)


def _fmt(schema: dict) -> dict:
    return {"type": "json_schema", "json_schema": {"name": "answer", "strict": True, "schema": schema}}


async def _call(client, limiter, task: Task, *, arm: str, user: str, schema: dict, out: Path, lock, meta: dict,
                effort: str = "high", cache_key: str | None = None) -> dict:
    payload = {"messages": [{"role": "system", "content": task.system}, {"role": "user", "content": user}],
               "max_tokens": MAX_TOKENS, "reasoning_effort": effort, "response_format": _fmt(schema)}
    if cache_key:
        payload["prompt_cache_key"] = cache_key
    t0 = time.time()
    res = await chat(client, limiter, payload, task.est(user) + 1500)
    fin = res["final"]
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "model": MODEL, "task": task.name, "arm": arm, "effort": effort,
           "max_tokens": MAX_TOKENS, **meta, "user_chars": len(user), "user_sha256": hashlib.sha256(user.encode()).hexdigest(),
           "attempts": res["attempts"], "ok": fin is not None, "wall_s": round(time.time() - t0, 2)}
    if fin:
        rec.update(id=fin["id"], usage=fin["usage"], finish_reason=fin["finish_reason"], latency_s=fin["latency_s"],
                   content=fin["content"])
    async with lock:
        with open(out, "a") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return rec


def parse(rec: dict):
    try:
        return json.loads(rec.get("content") or "")
    except (json.JSONDecodeError, TypeError):
        return None


# ---------------------------------------------------------------- full context

async def run_full(client, limiter, task: Task, questions: list[dict], out: Path, lock, meta: dict, effort="high") -> dict:
    user = task.header + "\n\n" + task.full_text + "\n\n" + task.ask(questions)
    key = "full-" + hashlib.sha256(task.full_text.encode()).hexdigest()[:24]
    return await _call(client, limiter, task, arm="full", user=user, schema=task.schema, out=out, lock=lock,
                       meta=meta | {"questions": [q["id"] for q in questions]}, effort=effort, cache_key=key)


async def run_closed(client, limiter, task: Task, questions: list[dict], out: Path, lock, meta: dict, effort="high") -> dict:
    """Control: the same questions with no corpus at all. Shows how much the reader already knows."""
    user = (task.header + "\n(The source text is NOT provided in this request. Answer from what you already know; "
            "give your best answer for every item.)\n\n" + task.ask(questions))
    return await _call(client, limiter, task, arm="closed", user=user, schema=task.schema, out=out, lock=lock,
                       meta=meta | {"questions": [q["id"] for q in questions]}, effort=effort)


# ---------------------------------------------------------------- retrieval

class Index:
    """BM25 and dense vectors over chunks of about `size` characters cut at line ends, never across units."""

    def __init__(self, task: Task, cache_dir: Path, size: int = 2800,
                 embed_model: str = "BAAI/bge-small-en-v1.5", rerank_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"):
        import bm25s
        self.task, self.embed_model, self.rerank_model = task, embed_model, rerank_model
        self.chunks: list[tuple[int, int, str]] = []          # (unit index, order within unit, text)
        for ui, u in enumerate(task.units):
            buf, n, k = [], 0, 0
            for line in u.text.split("\n"):
                while len(line) > size:                        # very long lines are cut hard
                    buf.append(line[:size]); line = line[size:]
                    self.chunks.append((ui, k, "\n".join(buf))); buf, n, k = [], 0, k + 1
                if n + len(line) > size and buf:
                    self.chunks.append((ui, k, "\n".join(buf))); buf, n, k = [], 0, k + 1
                buf.append(line); n += len(line) + 1
            if buf:
                self.chunks.append((ui, k, "\n".join(buf)))
        self.texts = [f"{task.units[ui].title}\n{t}" for ui, _, t in self.chunks]
        self._tok = lambda xs: bm25s.tokenize(xs, stopwords="en", show_progress=False)
        self.bm25 = bm25s.BM25()
        self.bm25.index(self._tok(self.texts), show_progress=False)
        cache_dir.mkdir(parents=True, exist_ok=True)
        sig = hashlib.sha256(("\x00".join(self.texts) + embed_model).encode()).hexdigest()[:16]
        f = cache_dir / f"emb-{task.name}-{sig}.npy"
        if f.exists():
            self.emb = np.load(f)
        else:
            from fastembed import TextEmbedding
            m = TextEmbedding(embed_model, threads=THREADS)
            self.emb = np.asarray(list(m.embed(self.texts, batch_size=16)), dtype=np.float32)
            np.save(f, self.emb)
        self._embedder = self._reranker = None

    def _embed_query(self, q: str) -> np.ndarray:
        if self._embedder is None:
            from fastembed import TextEmbedding
            self._embedder = TextEmbedding(self.embed_model, threads=THREADS)
        return np.asarray(list(self._embedder.query_embed([q]))[0], dtype=np.float32)

    def retrieve(self, query: str, k_each: int = 400, k_rerank: int = 300) -> list[int]:
        """Chunk ids, best first: reciprocal-rank fusion of BM25 and dense, then a cross-encoder rerank of the top
        k_rerank; the rest of the fused list follows in fused order. One call at a time, on a few threads."""
        with _ONE_AT_A_TIME:
            ids, _ = self.bm25.retrieve(self._tok([query]), k=min(k_each, len(self.texts)), show_progress=False)
            bm = [int(i) for i in ids[0]]
            dn = [int(i) for i in np.argsort(-(self.emb @ self._embed_query(query)))[:k_each]]
            score: dict[int, float] = {}
            for rank_list in (bm, dn):
                for r, i in enumerate(rank_list):
                    score[i] = score.get(i, 0.0) + 1.0 / (60 + r)
            fused = sorted(score, key=lambda i: -score[i])
            head, tail = fused[:k_rerank], fused[k_rerank:]
            if self._reranker is None:
                from fastembed.rerank.cross_encoder import TextCrossEncoder
                self._reranker = TextCrossEncoder(self.rerank_model, threads=THREADS)
            rr = list(self._reranker.rerank(query, [self.texts[i][:1600] for i in head], batch_size=16))
            return [head[j] for j in np.argsort(-np.asarray(rr))] + tail

    def pack(self, ranked: list[int], budget_tokens: int = RAG_BUDGET) -> tuple[str, list[int]]:
        """Best-ranked chunks until the budget is full, then laid out in corpus order."""
        used, chosen = 0, []
        for i in ranked:
            t = self.task.est(self.texts[i]) - 300 + 12
            if used + t > budget_tokens:
                continue
            used += t
            chosen.append(i)
        chosen.sort(key=lambda i: (self.chunks[i][0], self.chunks[i][1]))
        parts, last = [], None
        for i in chosen:
            ui, k, t = self.chunks[i]
            if last != ui:
                parts.append(f"=== {self.task.units[ui].title} ===")
            elif parts and self.chunks[chosen[chosen.index(i) - 1]][1] != k - 1:
                parts.append("[...]")
            parts.append(t)
            last = ui
        return "\n".join(parts), chosen


async def run_rag(client, limiter, task: Task, index: Index, question: dict, out: Path, lock, meta: dict, effort="high",
                  ranked: list[int] | None = None) -> dict:
    if ranked is None:
        ranked = await asyncio.to_thread(index.retrieve, question.get("query") or question["text"])
    text, chosen = index.pack(ranked)
    user = (task.header + "\n(The text below is a set of excerpts retrieved for this question, in the order they appear in "
            "the full corpus. \"[...]\" marks a gap.)\n\n" + text + "\n\n" + task.ask([question]))
    rec = await _call(client, limiter, task, arm="rag", user=user, schema=task.schema, out=out, lock=lock,
                      meta=meta | {"questions": [question["id"]], "retrieved_chunks": len(chosen),
                                   "retrieved_units": sorted({task.units[index.chunks[i][0]].id for i in chosen})}, effort=effort)
    return rec


# ---------------------------------------------------------------- map-reduce

NOTES_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["notes"], "properties": {
    "notes": {"type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["a_question", "b_evidence"],
              "properties": {"a_question": {"type": "integer"}, "b_evidence": {"type": "string"}}}}}}


def windows(task: Task, budget_tokens: int = MAP_BUDGET) -> list[list[Unit]]:
    out, cur, used = [], [], 0
    for u in task.units:
        pieces = [u]
        if task.est(u.text) > budget_tokens:               # a unit larger than a window is cut at line ends
            pieces, buf, n, k = [], [], 0, 1
            lim = int(budget_tokens * task.chars_per_token * 0.9)
            for line in u.text.split("\n"):
                if n + len(line) > lim and buf:
                    pieces.append(Unit(u.id, f"{u.title} (part {k})", "\n".join(buf))); buf, n, k = [], 0, k + 1
                buf.append(line); n += len(line) + 1
            pieces.append(Unit(u.id, f"{u.title} (part {k})", "\n".join(buf)))
        for p in pieces:
            t = task.est(p.text) - 300 + 12
            if used + t > budget_tokens and cur:
                out.append(cur); cur, used = [], 0
            cur.append(p); used += t
    if cur:
        out.append(cur)
    return out


async def _ready(rec: dict) -> dict:
    return rec


async def run_mapreduce(client, limiter, task: Task, questions: list[dict], out: Path, lock, meta: dict, effort="high",
                        done_maps: dict | None = None) -> dict:
    wins = windows(task)
    map_instr = ("You are reading ONE PART of a larger corpus (part {i} of {n}). Other readers have the other parts. "
                 "Do not answer the questions. For each question, write down everything in THIS part that could help answer it: "
                 "quote identifiers, names, numbers and the relevant wording exactly, and say where it is (the === heading). "
                 "Include facts that only become useful when combined with other parts. If this part has nothing for a question, leave it out.\n\n")

    async def one(i: int, w: list[Unit]) -> dict:
        user = (task.header + f"\n(part {i + 1} of {len(wins)})\n\n" + task.render(w) + "\n\n"
                + map_instr.format(i=i + 1, n=len(wins)) + "THE QUESTIONS (for context)\n" + task.ask(questions))
        return await _call(client, limiter, task, arm="map", user=user, schema=NOTES_SCHEMA, out=out, lock=lock,
                           meta=meta | {"questions": [q["id"] for q in questions], "part": i + 1, "parts": len(wins)}, effort=effort)

    done = done_maps or {}
    maps = await asyncio.gather(*[(_ready(done[i + 1]) if i + 1 in done else one(i, w)) for i, w in enumerate(wins)])
    blocks = []
    for i, r in enumerate(maps):
        p = parse(r) or {"notes": []}
        lines = [f"[question {n['a_question']}] {n['b_evidence']}" for n in p.get("notes", []) if n.get("b_evidence")]
        blocks.append(f"--- notes from part {i + 1} of {len(wins)} ---\n" + ("\n".join(lines) if lines else "(nothing relevant)"))
    notes = "\n\n".join(blocks)
    limit = int(RAG_BUDGET * task.chars_per_token)
    truncated = len(notes) > limit
    if truncated:                                           # keep an equal share of every part's notes
        share = limit // len(blocks)
        notes = "\n\n".join(b[:share] for b in blocks)
    user = (task.header + "\n(You do not have the corpus. Below are notes taken by readers who each saw one part of it.)\n\n"
            + notes + "\n\n" + task.ask(questions))
    return await _call(client, limiter, task, arm="reduce", user=user, schema=task.schema, out=out, lock=lock,
                       meta=meta | {"questions": [q["id"] for q in questions], "parts": len(wins), "notes_chars": len(notes),
                                    "notes_truncated": truncated,
                                    "map_ok": sum(1 for r in maps if r["ok"]), "map_prompt_tokens": [((r.get("usage") or {}).get("prompt_tokens")) for r in maps]},
                       effort=effort)
