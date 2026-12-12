#!/usr/bin/env python3
"""The narration, as templates over the data the video shows. Nothing is typed in by hand: every number comes from
demo/take.json (one real run of `python -m testreach.ask`) or results/scores.json (the scorer's output).

  python demo/script.py            prints the beats as JSON (id, text, minVisualS)
  python demo/script.py --check    exits 1 if the scores are not final (fewer than three runs in an arm, no decision)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parent
ROOT = DEMO.parent
WORD = {0: "none", 1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine",
        10: "ten", 11: "eleven", 12: "twelve"}


def load() -> tuple[dict, dict]:
    return json.load(open(DEMO / "take.json")), json.load(open(ROOT / "results" / "scores.json"))


def final(scores: dict) -> bool:
    arms = scores.get("arms", {})
    need = ("full", "rag", "mapreduce", "mapreduce8", "agent", "closed")
    return all(arms.get(a, {}).get("runs") == 3 for a in need) and "decision" in scores and "addendum_agent" in scores


def f1(scores: dict, arm: str) -> str:
    xs = scores["arms"][arm]["f1_by_run"]
    return f"{sum(xs) / len(xs):.2f}"


def n(x: int) -> str:
    return WORD.get(x, str(x))


def beats() -> list[dict]:
    take, scores = load()
    key, named, direct = set(take["key"]), set(take["named"]), set(take["direct"])
    hit, wrong = len(key & named), len(named - key)
    mentions = "none of them mention it by name" if not direct else (
        f"only {n(len(direct))} of them {'mentions' if len(direct) == 1 else 'mention'} it by name")
    found = (f"Savant found {n(hit)} of the {n(len(key))}" + ("" if not wrong else f", with {n(wrong)} wrong {'file' if wrong == 1 else 'files'}")
             + ", in a single request.")
    a = scores["arms"]
    dec, ad = scores.get("decision", {}), scores.get("addendum_agent", {})
    won, won_agent = dec.get("full_corpus_clearly_wins"), ad.get("full_corpus_clearly_wins")
    if not final(scores):
        verdict = "These are partial numbers: the runs are still going, and the decision waits for all of them."
    elif won and won_agent:
        verdict = "By the rule fixed before the runs, the whole repository wins, against all of them."
    elif won:
        verdict = "It beats retrieval and map-reduce by the rule fixed in advance. It does not clearly beat the search agent."
    else:
        verdict = "By the rule we fixed before the runs, the whole repository does not clearly win."
    runs = min(a[k]["runs"] for k in a if "runs" in a[k])
    table = (f"Across {scores['functions']} functions, {n(runs)} {'run' if runs == 1 else 'runs'} each, the whole repository scores {f1(scores, 'full')}. "
             if "full" in a else "")
    rest = []
    if "rag" in a:
        rest.append(f"Retrieval into 128K scores {f1(scores, 'rag')}")
    if "mapreduce8" in a:
        mr = max((f1(scores, k) for k in ("mapreduce8", "mapreduce") if k in a), key=float)
        rest.append(f"map-reduce, at best, {mr}")
    table += ("; ".join(rest) + ". ") if rest else ""
    if "agent" in a:
        table += f"A search agent that never holds more than 128K scores {f1(scores, 'agent')}. "
    return [
        {"id": "1-ask", "minVisualS": 5.0, "text":
            f"Which test files run this function? We give Savant all of networkx, {take['files']} files with their tests, "
            f"in one request: {take['usage']['prompt_tokens'] / 1e6:.2f} million tokens."},
        {"id": "2-run", "minVisualS": 9.0, "text":
            f"Here is one real run. {n(len(key)).capitalize()} test files execute this {dict(private='helper', public='function', method='method')[take['kind']]}, and {mentions}. {found}"},
        {"id": "3-table", "minVisualS": 10.0, "text": table + verdict},
        {"id": "4-check", "minVisualS": 4.5, "text":
            "The questions and the scoring rule were committed before the runs. Every API record is in the repo, and CI rebuilds the table."},
    ]


if __name__ == "__main__":
    if "--check" in sys.argv:
        ok = final(load()[1])
        print("scores are final:", ok)
        sys.exit(0 if ok else 1)
    print(json.dumps(beats(), indent=1))
