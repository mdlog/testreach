"""Scores raw API records against the coverage key and writes the comparison table.

  python -m testreach.score                      reads results/raw/*.jsonl, writes results/table.md and results/scores.json
  python -m testreach.score <raw dir> <out dir>

Rule (fixed before any registered run; PREREGISTRATION.md has the same text)
  For each function: G = the test files the arm named, K = the test files that execute it (the key).
  precision = |G and K| / |G| (0 when G is empty), recall = |G and K| / |K|, F1 from the two.
  An answer belongs to a function of the request if its a_function is the function's id as listed; failing that, if it is
  the part after "::" or the bare function name and exactly one function of that request fits.
  A function with no usable answer (request failed, reply did not parse, function left out) scores 0. Nothing is dropped.
  Headline per run: the mean F1 over all registered functions. Reported as the mean over runs with the lowest and highest run.
"""
from __future__ import annotations

import collections
import json
import random
import re
import statistics as st
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARMS = [("full", "Full corpus in one request (2 functions per request)"),
        ("rag", "Retrieval into a window of at most 128K (1 per request)"),
        ("mapreduce", "Map-reduce over ~100K windows (2 per request)"),
        ("mapreduce8", "Map-reduce over ~100K windows (8 per request)"),
        ("closed", "No corpus: what the model already knows (2 per request)"),
        ("full8", "*Full corpus, 8 functions per request (comparison only)*"),
        ("agent", "*Addendum: search agent, at most 128K per request, up to 21 requests per function*")]
SHORT = ("rag", "mapreduce", "mapreduce8")      # the arms the full-corpus arm has to beat
CAPPED = SHORT + ("agent",)                     # every arm whose requests must stay at or below WINDOW_LIMIT
WINDOW_LIMIT = 128_000
MARGIN = 0.10               # decision rule: the full-corpus arm must lead each short-context arm by at least this much F1


def score_one(q: dict, got: set[str] | None) -> dict:
    g = got or set()
    key, direct, indirect = set(q["tests"]), set(q["direct"]), set(q["indirect"])
    tp = g & key
    p = len(tp) / len(g) if g else 0.0
    r = len(tp) / len(key)
    return {"id": q["id"], "kind": q["kind"], "answered": got is not None, "n_key": len(key), "n_got": len(g), "tp": len(tp),
            "precision": p, "recall": r, "f1": 2 * p * r / (p + r) if p + r else 0.0,
            "direct_found": len(g & direct), "direct_total": len(direct), "indirect_found": len(g & indirect), "indirect_total": len(indirect)}


def answers(rec: dict, asked: list[dict]) -> dict[str, set[str]]:
    """function id -> set of test files named, for the functions asked in this request."""
    if not rec.get("ok"):
        return {}
    try:
        data = json.loads(rec.get("content") or "")
    except json.JSONDecodeError:
        return {}
    out = {}
    for a in data.get("answers", []) if isinstance(data, dict) else []:
        if not isinstance(a, dict):
            continue
        name = str(a.get("a_function", "")).split("  (")[0].strip()
        hits = [q for q in asked if q["id"] == name] or [q for q in asked if name in (q["id"].split("::")[1], q["name"])]
        if len(hits) == 1 and hits[0]["id"] not in out:
            out[hits[0]["id"]] = {str(x).strip() for x in a.get("b_test_files", []) if isinstance(x, str)}
    return out


def collect(raw_dir: Path, questions: list[dict]):
    """got[arm][run][function id] = set of files (absent if no usable answer); recs[arm] = every record, failed ones included."""
    by_id = {q["id"]: q for q in questions}
    got: dict = collections.defaultdict(lambda: collections.defaultdict(dict))
    recs: dict = collections.defaultdict(list)
    for path in sorted(raw_dir.glob("*.jsonl")):
        for line in path.read_text().splitlines():
            r = json.loads(line)
            arm = path.stem                      # one file per arm
            recs[arm].append(r)
            if r["arm"] in ("map", "step"):       # note-taking requests and the agent's steps carry no answer
                continue
            got[arm][r.get("run", 0)].update(answers(r, [by_id[i] for i in r["questions"] if i in by_id]))
    return got, recs


def baselines(questions: list[dict], repo: Path) -> dict:
    """Two rows that need no model: grep for the function's name, and running every test file."""
    from . import corpus
    tests = corpus.test_files(repo)
    texts = {t: (repo / t).read_text(encoding="utf-8") for t in tests}
    rows = {"Name match (grep)": [], "Run every test file": []}
    for q in questions:
        pat = re.compile(r"\b" + re.escape(q["name"]) + r"\b")
        rows["Name match (grep)"].append(score_one(q, {t for t in tests if pat.search(texts[t])}))
        rows["Run every test file"].append(score_one(q, set(tests)))
    return rows


def summarize(rows: list[dict]) -> dict:
    n = len(rows)
    df, dt = sum(r["direct_found"] for r in rows), sum(r["direct_total"] for r in rows)
    i_f, it = sum(r["indirect_found"] for r in rows), sum(r["indirect_total"] for r in rows)
    got, tp = sum(r["n_got"] for r in rows), sum(r["tp"] for r in rows)
    return {"f1": sum(r["f1"] for r in rows) / n, "precision": tp / got if got else 0.0, "recall_direct": df / dt if dt else 0.0,
            "recall_indirect": i_f / it if it else 0.0, "selected_per_function": got / n, "unanswered": sum(not r["answered"] for r in rows)}


def fmt(xs: list[float]) -> str:
    return f"**{st.mean(xs):.2f}** ({min(xs):.2f}–{max(xs):.2f})"


def pct(xs: list[float]) -> str:
    return f"{100 * st.mean(xs):.0f}% ({100 * min(xs):.0f}–{100 * max(xs):.0f})"


def bootstrap(d: list[float], n: int = 10_000, seed: int = 1) -> tuple[float, float]:
    """95% interval for the mean of per-function differences, resampling functions."""
    rng = random.Random(seed)
    means = sorted(sum(rng.choices(d, k=len(d))) / len(d) for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n) - 1]


def main(raw_dir: Path = ROOT / "results" / "raw", out_dir: Path = ROOT / "results") -> None:
    from . import corpus, questions as Q
    qs = Q.load()
    repo = corpus.fetch()
    got, recs = collect(raw_dir, qs)
    L: list[str] = []
    scores: dict = {"functions": len(qs), "arms": {}}
    rows_of: dict = {}
    n_tests = len(corpus.test_files(repo))
    L.append(f"{len(qs)} functions and {sum(len(q['tests']) for q in qs)} (function, test file) pairs to find: "
             f"{sum(len(q['direct']) for q in qs)} where the test file mentions the function's name and "
             f"{sum(len(q['indirect']) for q in qs)} where it never does. The repository has {n_tests} test files. "
             "Mean over runs (lowest–highest run).\n")
    L.append("| | runs | F1 per function | precision | recall: test names the function | recall: test never names it | requests per run | prompt tokens per run |")
    L.append("|---|---|---|---|---|---|---|---|")
    for arm, label in ARMS:
        runs = sorted(got.get(arm, {}))
        if not runs:
            continue
        per_run = []
        for run in runs:
            rows = [score_one(q, got[arm][run].get(q["id"])) for q in qs]
            rows_of[(arm, run)] = rows
            per_run.append(summarize(rows))
        sent = [r for r in recs[arm] if r["arm"] != "episode"]      # an "episode" record is the agent's answer, not a request
        ok = [r for r in sent if r.get("ok")]
        L.append(f"| {label} | {len(runs)} | {fmt([s['f1'] for s in per_run])} | {pct([s['precision'] for s in per_run])} | "
                 f"{pct([s['recall_direct'] for s in per_run])} | {pct([s['recall_indirect'] for s in per_run])} | "
                 f"{len(sent) / len(runs):,.0f} | {sum(r['usage']['prompt_tokens'] for r in ok) / len(runs) / 1e6:,.1f}M |")
        scores["arms"][arm] = {"runs": len(runs), "f1_by_run": [round(s["f1"], 4) for s in per_run],
                               "precision_by_run": [round(s["precision"], 4) for s in per_run],
                               "recall_direct_by_run": [round(s["recall_direct"], 4) for s in per_run],
                               "recall_indirect_by_run": [round(s["recall_indirect"], 4) for s in per_run],
                               "unanswered": sum(s["unanswered"] for s in per_run)}
    for label, rows in baselines(qs, repo).items():
        s = summarize(rows)
        scores["arms"][label] = {k: round(v, 4) for k, v in s.items()}
        L.append(f"| *{label}, no model* | - | {s['f1']:.2f} | {100 * s['precision']:.0f}% | {100 * s['recall_direct']:.0f}% | "
                 f"{100 * s['recall_indirect']:.0f}% | - | - |")

    L.append("\n### By kind of function\n")
    L.append("F1 per function, mean over runs.\n")
    L.append("| | public functions | private helpers | methods | functions with no usable answer |")
    L.append("|---|---|---|---|---|")
    for arm, label in ARMS:
        runs = sorted(got.get(arm, {}))
        if runs:
            cells = [f"{st.mean(st.mean(r['f1'] for r in rows_of[(arm, run)] if r['kind'] == kind) for run in runs):.2f}" for kind in ("public", "private", "method")]
            L.append(f"| {label} | " + " | ".join(cells) + f" | {scores['arms'][arm]['unanswered']} of {len(qs) * len(runs)} |")

    L.append("\n### What the API reported\n")
    L.append("Every request is in `results/raw/`, with the `usage` object as the API returned it.\n")
    L.append("| | requests ok / sent | prompt tokens per request (lowest–highest) | prompt tokens, total | of which served from cache | output tokens, total | seconds per request, median (longest) | attempts refused or failed (HTTP status: count) |")
    L.append("|---|---|---|---|---|---|---|---|")
    over = 0
    for arm, label in ARMS:
        rs = [r for r in recs.get(arm, []) if r["arm"] != "episode"]
        ok = [r for r in rs if r.get("ok")]
        if not ok:
            continue
        refused = collections.Counter(str(a.get("status")) for r in rs for a in r["attempts"] if not a.get("ok"))
        pt = [r["usage"]["prompt_tokens"] for r in ok]
        cached = sum((r["usage"].get("prompt_tokens_details") or {}).get("cached_tokens") or 0 for r in ok)
        lat = [r["latency_s"] for r in ok]
        if arm in CAPPED:
            over += sum(p > WINDOW_LIMIT for p in pt)
        L.append(f"| {label} | {len(ok)} / {len(rs)} | {min(pt):,}–{max(pt):,} | {sum(pt):,} | {cached:,} | "
                 f"{sum(r['usage']['completion_tokens'] for r in ok):,} | {st.median(lat):.0f} ({max(lat):.0f}) | "
                 f"{', '.join(f'{k}: {v}' for k, v in sorted(refused.items())) or 'none'} |")
        scores["arms"][arm] |= {"requests_ok": len(ok), "requests_sent": len(rs), "prompt_tokens_total": sum(pt), "prompt_tokens_max": max(pt)}
    L.append(f"\nRequests of the short-context arms (retrieval, map-reduce, search agent) above {WINDOW_LIMIT:,} prompt tokens: **{over}**.")
    scores["short_context_requests_over_limit"] = over

    L.append("\n### The decision rule, applied\n")
    if all(sorted(got.get(a, {})) for a in ("full",) + SHORT):
        mean_f1 = lambda arm: {q["id"]: st.mean(rows_of[(arm, run)][i]["f1"] for run in sorted(got[arm])) for i, q in enumerate(qs)}
        f_run = scores["arms"]["full"]["f1_by_run"]
        full = mean_f1("full")
        verdict, scores["decision"] = True, {}
        L.append(f"| comparison | mean F1 difference at least {MARGIN:.2f} | worst full-corpus run above the other arm's best run | 95% interval of the difference excludes zero |")
        L.append("|---|---|---|---|")
        for arm, label in ARMS[1:4]:
            o_run = scores["arms"][arm]["f1_by_run"]
            other = mean_f1(arm)
            lo, hi = bootstrap([full[k] - other[k] for k in full])
            diff = st.mean(f_run) - st.mean(o_run)
            t = (diff >= MARGIN, min(f_run) > max(o_run), lo > 0)
            verdict &= all(t)
            L.append(f"| full corpus (2 per request) vs {label.lower()} | {diff:+.2f} ({'yes' if t[0] else 'no'}) | {min(f_run):.2f} vs {max(o_run):.2f} ({'yes' if t[1] else 'no'}) | "
                     f"{lo:+.2f} to {hi:+.2f} ({'yes' if t[2] else 'no'}) |")
            scores["decision"][arm] = {"difference": round(diff, 4), "margin_met": t[0], "every_run_above": t[1],
                                       "bootstrap_95": [round(lo, 4), round(hi, 4)], "interval_excludes_zero": t[2]}
        L.append(f"\n**Result: the full-corpus arm {'clearly wins' if verdict else 'does NOT clearly win'} under the rule fixed in advance.**")
        scores["decision"]["full_corpus_clearly_wins"] = verdict
        if sorted(got.get("agent", {})):
            o_run = scores["arms"]["agent"]["f1_by_run"]
            other = mean_f1("agent")
            lo, hi = bootstrap([full[k] - other[k] for k in full])
            diff = st.mean(f_run) - st.mean(o_run)
            t = (diff >= MARGIN, min(f_run) > max(o_run), lo > 0)
            L.append("\n### Addendum: the same three checks against the search agent\n")
            L.append("Registered in the addendum to PREREGISTRATION.md before the agent's first request. It does not change the result above.\n")
            L.append(f"| comparison | mean F1 difference at least {MARGIN:.2f} | worst full-corpus run above the agent's best run | 95% interval of the difference excludes zero |")
            L.append("|---|---|---|---|")
            L.append(f"| full corpus (2 per request) vs search agent | {diff:+.2f} ({'yes' if t[0] else 'no'}) | {min(f_run):.2f} vs {max(o_run):.2f} ({'yes' if t[1] else 'no'}) | "
                     f"{lo:+.2f} to {hi:+.2f} ({'yes' if t[2] else 'no'}) |")
            L.append(f"\n**Against the search agent the full-corpus arm {'clearly wins' if all(t) else 'does NOT clearly win'} by the same three checks.**")
            scores["addendum_agent"] = {"difference": round(diff, 4), "margin_met": t[0], "every_run_above": t[1],
                                        "bootstrap_95": [round(lo, 4), round(hi, 4)], "interval_excludes_zero": t[2],
                                        "full_corpus_clearly_wins": all(t)}
    else:
        L.append("Not all arms have been run yet.")
    text = "\n".join(L) + "\n"
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "table.md").write_text(text)
    (out_dir / "scores.json").write_text(json.dumps(scores, indent=1, sort_keys=True) + "\n")
    print(text)


if __name__ == "__main__":
    main(*[Path(x) for x in sys.argv[1:3]])
