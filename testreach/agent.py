"""A short-context search agent: the same reader, never more than 128K tokens in a request, but free to search and read.

One episode per function. At every step Savant gets the task, the function, its own latest notes, a one-line log of
every action it has taken, and as many of its most recent results as fit in the budget. It replies with notes and up
to four actions:

  search   a Python regular expression matched against every line of every .py file (optionally only under a path
           prefix); returns "path:line: text" for the first 80 matching lines and, if there are more, how many
           matches each file has
  read     250 lines of a file from a start line
  files    the file paths under a prefix

or with its answer. After STEPS steps one last request must answer. Every request is written to the raw file with
its usage object; a final "episode" record holds the answer in the same shape the other arms return.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from pathlib import Path

from .arms import Task, _call, parse

STEPS = 20                 # requests that may ask for actions; one more may follow that has to answer
ACTIONS_PER_STEP = 4
SEARCH_LINES = 80
READ_LINES = 250
LINE_CHARS = 240
BUDGET = 100_000           # estimated tokens of one request; the ceiling of 128,000 is checked against usage

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["a_notes", "b_actions", "c_done", "d_test_files"], "properties": {
    "a_notes": {"type": "string"},
    "b_actions": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                  "required": ["a_kind", "b_pattern", "c_path", "d_start"],
                  "properties": {"a_kind": {"type": "string"}, "b_pattern": {"type": "string"}, "c_path": {"type": "string"},
                                 "d_start": {"type": "integer"}}}},
    "c_done": {"type": "boolean"},
    "d_test_files": {"type": "array", "items": {"type": "string"}}}}

TOOLS = f"""(The source is NOT in this message. You can search it and read parts of it, step by step.)

HOW TO WORK
Each reply is one step. In a step you may ask for up to {ACTIONS_PER_STEP} actions; their results arrive in the next message.
  a_kind "search": b_pattern is a Python regular expression, matched against every line of every .py file. c_path may hold a
                   path prefix (for example "networkx/algorithms/flow/") to search only there; leave it empty to search everything.
                   You get the first {SEARCH_LINES} matching lines as path:line: text and, if there are more, the number of matches per file.
  a_kind "read":   c_path is a file path, d_start the first line to show. You get {READ_LINES} lines.
  a_kind "files":  c_path is a path prefix. You get the file paths under it.
Fields an action does not use stay empty ("" or 0).
You have at most {STEPS} steps. Old results are removed when the conversation grows too long, and only the notes of your LATEST
step are shown to you again, so each step's a_notes must carry forward everything you have established and still need.
When you have established the answer, set c_done to true, give the test files in d_test_files and leave b_actions empty.
d_test_files is a list with one file path per item and nothing else in it, e.g. ["networkx/algorithms/tests/test_planarity.py"].
Until then keep c_done false and d_test_files empty.
(The task text below was written for a reply format with "=== headings" and "a_function": here, give file paths as the tools
show them, and put your answer in d_test_files.)"""


class Repo:
    def __init__(self, task: Task):
        self.files = {u.id: u.text.split("\n") for u in task.units}

    def search(self, pattern: str, prefix: str) -> tuple[str, str]:
        desc = f"search /{pattern}/" + (f" under {prefix}" if prefix else "")
        if not pattern or len(pattern) > 300:
            return desc, "error: the pattern is empty or longer than 300 characters"
        try:
            rx = re.compile(pattern)
        except re.error as e:
            return desc, f"error: not a valid regular expression ({e})"
        shown, per_file, t0 = [], {}, time.time()
        for path, lines in self.files.items():
            if prefix and not path.startswith(prefix):
                continue
            for n, line in enumerate(lines, 1):
                if rx.search(line):
                    per_file[path] = per_file.get(path, 0) + 1
                    if len(shown) < SEARCH_LINES:
                        shown.append(f"{path}:{n}: {line.strip()[:LINE_CHARS]}")
            if time.time() - t0 > 10:
                return desc, "error: the search took too long; use a simpler pattern"
        total = sum(per_file.values())
        if not total:
            return desc + " -> 0 matches", "no matches"
        out = "\n".join(shown)
        if total > len(shown):
            out += (f"\n... {total - len(shown)} more matching lines. Matches per file ({len(per_file)} files): "
                    + ", ".join(f"{p} ({c})" for p, c in list(per_file.items())[:150]))
        return desc + f" -> {total} matches in {len(per_file)} files", out

    def read(self, path: str, start: int) -> tuple[str, str]:
        desc = f"read {path} from line {start}"
        if path not in self.files:
            base = path.rsplit("/", 1)[-1]
            near = [p for p in self.files if p.endswith("/" + base)][:10]
            return desc + " -> no such file", "error: no such file" + (f"; did you mean: {', '.join(near)}" if near else "")
        lines = self.files[path]
        start = max(1, min(start or 1, len(lines)))
        end = min(len(lines), start + READ_LINES - 1)
        body = "\n".join(f"{n}: {lines[n - 1]}" for n in range(start, end + 1))
        return f"read {path} lines {start}-{end} of {len(lines)}", body

    def list(self, prefix: str) -> tuple[str, str]:
        hits = [p for p in self.files if p.startswith(prefix)]
        return f"files under {prefix or '(everything)'} -> {len(hits)}", "\n".join(hits[:400]) + ("\n..." if len(hits) > 400 else "") or "none"

    def act(self, a: dict) -> tuple[str, str]:
        kind = str(a.get("a_kind", "")).strip().lower()
        if kind == "search":
            return self.search(str(a.get("b_pattern", "")), str(a.get("c_path", "")).strip())
        if kind == "read":
            return self.read(str(a.get("c_path", "")).strip(), int(a.get("d_start") or 1))
        if kind == "files":
            return self.list(str(a.get("c_path", "")).strip())
        return f"unknown action {kind!r}", "error: a_kind must be search, read or files"


def paths(items) -> list[str]:
    """The file paths in the agent's answer. In the pilot the agent sometimes put a whole sentence in one item
    ("7. <function>: a.py; b.py"), so every item is split at commas, semicolons and spaces and only the pieces that are
    .py paths are kept; a piece with "::" in it names a function, not a file, and is dropped."""
    out = []
    for x in items if isinstance(items, list) else []:
        for piece in re.split(r"[;,\s]+", str(x)):
            piece = piece.strip().strip("\"'`()[].:")
            if piece.endswith(".py") and "::" not in piece and piece not in out:
                out.append(piece)
    return out


def render(task: Task, question: dict, steps: list[dict], last: bool) -> str:
    head = task.header + "\n" + TOOLS + "\n\n" + task.ask([question])
    if not steps:
        return head + f"\n\nThis is step 1 of {STEPS}."
    log = "\n".join(f"step {i + 1}: " + ("; ".join(d for d, _ in s["results"]) or "(no actions)") for i, s in enumerate(steps))
    notes = steps[-1]["notes"]
    tail = ("\n\nYou have no steps left. Set c_done to true and give your answer now." if last
            else f"\n\nThis is step {len(steps) + 1} of {STEPS}.")
    budget = int((BUDGET - 300) * task.chars_per_token / 1.03)
    used = len(head) + len(log) + len(notes) + len(tail) + 400
    blocks: list[str] = []
    for i in range(len(steps) - 1, -1, -1):                 # newest results first, as many as fit
        b = f"--- results of step {i + 1} ---\n" + "\n\n".join(f"[{d}]\n{r}" for d, r in steps[i]["results"])
        if used + len(b) > budget:
            if not blocks:                                   # even the newest step alone is too long: cut it
                blocks.append(b[:max(0, budget - used)] + "\n[cut]")
            break
        blocks.insert(0, b)
        used += len(b)
    dropped = len(steps) - len(blocks)
    return (head + "\n\nEVERY ACTION YOU HAVE TAKEN\n" + log + "\n\nYOUR NOTES FROM YOUR LATEST STEP\n" + (notes or "(none)")
            + "\n\nRESULTS" + (f" (those of the first {dropped} steps have been removed)" if dropped else "") + "\n" + "\n\n".join(blocks) + tail)


async def run_agent(client, limiter, task: Task, repo: Repo, question: dict, out: Path, lock, meta: dict, effort="high") -> dict:
    episode = uuid.uuid4().hex[:12]
    steps: list[dict] = []
    answer, ended, failed = None, "forced", False
    for k in range(STEPS + 1):
        last = k == STEPS
        rec = await _call(client, limiter, task, arm="step", user=render(task, question, steps, last), schema=SCHEMA, out=out, lock=lock,
                          meta=meta | {"questions": [question["id"]], "episode": episode, "step": k + 1}, effort=effort)
        p = parse(rec)
        if not rec["ok"] or not isinstance(p, dict):
            failed = True
            break
        if p.get("c_done") or last:
            answer = paths(p.get("d_test_files", []))
            ended = "answered" if p.get("c_done") and not last else "forced"
            break
        actions = [a for a in p.get("b_actions", []) if isinstance(a, dict)][:ACTIONS_PER_STEP]
        steps.append({"notes": str(p.get("a_notes", "")), "results": [await asyncio.to_thread(repo.act, a) for a in actions]})
    content = json.dumps({"answers": [{"a_function": question["id"], "b_test_files": answer}]}) if answer is not None else None
    ep = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "arm": "episode", **meta, "questions": [question["id"]], "episode": episode,
          "ok": answer is not None, "ended": "failed" if failed else ended, "steps": len(steps) + (0 if failed else 1),
          "actions": [d for s in steps for d, _ in s["results"]], "attempts": [], "content": content}
    async with lock:
        with open(out, "a") as f:
            f.write(json.dumps(ep, ensure_ascii=False) + "\n")
    return ep
