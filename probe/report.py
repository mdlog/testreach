"""Turns results/raw/*.jsonl into the probe tables (markdown on stdout)."""
from __future__ import annotations

import json
import statistics as st
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = {"T1": "lookup", "T2": "two-step chain", "T3": "enumeration", "T4": "absence", "T5": "contradiction"}


def load(paths):
    best = {}
    refusals = []
    for p in paths:
        for line in Path(p).read_text().splitlines():
            try:
                r = json.loads(line)
            except Exception:
                continue
            for a in r["attempts"]:
                if not a["ok"]:
                    refusals.append((r["unit"]["target_tokens"], r["task"], a["status"], (a["error_body"] or a["exception"] or "")[:160]))
            if r["ok"] or r["key"] not in best:
                best[r["key"]] = r
    return list(best.values()), refusals


def fmt(xs, pct=True):
    if not xs:
        return "-"
    m = st.mean(xs)
    f = (lambda v: f"{100 * v:.0f}%") if pct else (lambda v: f"{v:.0f}")
    return f"{f(m)} ({f(min(xs))}-{f(max(xs))}, n={len(xs)})"


def size_label(t):
    return f"{t / 1e6:g}M"


def main(paths, effort="high"):
    recs, refusals = load(paths)
    recs = [r for r in recs if r["effort"] == effort]
    sizes = sorted({r["unit"]["target_tokens"] for r in recs})
    ok = [r for r in recs if r["ok"]]
    by = defaultdict(list)
    for r in ok:
        by[(r["unit"]["target_tokens"], r["task"])].append(r)

    print(f"## A. Score by context size and task (reasoning effort `{effort}`)\n")
    print("Each cell: mean over independent archives (min-max, number of runs). T1/T2 are accuracy; T3-T5 are F1.\n")
    print("| task | " + " | ".join(size_label(s) for s in sizes) + " |")
    print("|---|" + "---|" * len(sizes))
    for t, name in TASKS.items():
        print(f"| {t} {name} | " + " | ".join(fmt([r["grade"]["primary"] for r in by[(s, t)]]) for s in sizes) + " |")

    print("\n## B. Score by position of the evidence (fifths of the archive, pooled over runs)\n")
    print("Cells are correct/total. T2 rows use chains whose three records all sit inside one fifth; `spread` chains have their records in three different fifths.\n")

    def band_table(task, title, item_ok=lambda i: i["ok"], sel=lambda i: True, band=lambda i: i["band"]):
        print(f"**{title}**\n")
        print("| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |")
        print("|---|---|---|---|---|---|")
        for s in sizes:
            cells = defaultdict(lambda: [0, 0])
            for r in by[(s, task)]:
                for i in r["grade"]["items"]:
                    if sel(i):
                        cells[band(i)][0] += bool(item_ok(i))
                        cells[band(i)][1] += 1
            print(f"| {size_label(s)} | " + " | ".join(f"{cells[b][0]}/{cells[b][1]}" if cells[b][1] else "-" for b in range(5)) + " |")
        print()

    band_table("T1", "T1 lookup: access code correct")
    band_table("T2", "T2 two-step chain: final code correct (records within one fifth)", sel=lambda i: i["kind"] == "band")
    print("**T2 detail: where chains break (all chains, correct/total)**\n")
    print("| size | step 1 (manager) | step 2 (manager's manager) | final code | spread chains final |")
    print("|---|---|---|---|---|")
    for s in sizes:
        items = [i for r in by[(s, "T2")] for i in r["grade"]["items"]]
        sp = [i for i in items if i["kind"] == "spread"]
        if items:
            print(f"| {size_label(s)} | {sum(i['hop1'] for i in items)}/{len(items)} | {sum(i['hop2'] for i in items)}/{len(items)} | "
                  f"{sum(i['ok'] for i in items)}/{len(items)} | {sum(i['ok'] for i in sp)}/{len(sp)} |")
    print()
    band_table("T3", "T3 enumeration: true holders found (recall)")
    band_table("T4", "T4 absence: listed ids that do have a record and were correctly left out")

    print("**T3-T5 detail (means over runs)**\n")
    print("| size | T3 precision | T3 recall | T3 exact count | T4 precision | T4 recall | T5 precision | T5 recall | T5 recall near/far | T5 agreeing pairs wrongly flagged |")
    print("|---|---|---|---|---|---|---|---|---|---|")
    for s in sizes:
        def m(task, f):
            xs = [r["grade"][f] for r in by[(s, task)]]
            return f"{100 * st.mean(xs):.0f}%" if xs else "-"
        t3 = by[(s, "T3")]
        t5i = [i for r in by[(s, "T5")] for i in r["grade"]["items"]]
        near, far = [i for i in t5i if not i["far"]], [i for i in t5i if i["far"]]
        nf = f"{sum(i['ok'] for i in near)}/{len(near)} / {sum(i['ok'] for i in far)}/{len(far)}" if t5i else "-"
        ag = sum(r["grade"]["agreeing_flagged"] for r in by[(s, "T5")])
        print(f"| {size_label(s)} | {m('T3','precision')} | {m('T3','recall')} | {sum(r['grade']['count_exact'] for r in t3)}/{len(t3)} | "
              f"{m('T4','precision')} | {m('T4','recall')} | {m('T5','precision')} | {m('T5','recall')} | {nf} | {ag} |")

    print("\n## C. What the API reported\n")
    print("| size | requests ok/total | prompt_tokens (min-max) | cached_tokens seen | latency s, first request on an archive (median) | latency s, later requests (median, max) | reasoning tokens (median) | answers that failed to parse |")
    print("|---|---|---|---|---|---|---|---|")
    for s in sizes:
        rs = [r for r in recs if r["unit"]["target_tokens"] == s]
        oks = [r for r in rs if r["ok"]]
        if not oks:
            print(f"| {size_label(s)} | 0/{len(rs)} | - | - | - | - | - | - |")
            continue
        pt = [r["usage"]["prompt_tokens"] for r in oks]
        cached = [(r["usage"].get("prompt_tokens_details") or {}).get("cached_tokens") or 0 for r in oks]
        cold = [r["latency_s"] for r in oks if r["task"] == "T1"]
        warm = [r["latency_s"] for r in oks if r["task"] != "T1"]
        rt = [(r["usage"].get("completion_tokens_details") or {}).get("reasoning_tokens") or 0 for r in oks]
        bad = sum(not r["grade"]["parsed"] for r in oks)
        print(f"| {size_label(s)} | {len(oks)}/{len(rs)} | {min(pt):,}-{max(pt):,} | {sum(c > 0 for c in cached)}/{len(oks)} (max {max(cached):,}) | "
              f"{st.median(cold):.0f} | {st.median(warm):.0f}, {max(warm):.0f} | {st.median(rt):,.0f} | {bad} |" if warm and cold else
              f"| {size_label(s)} | {len(oks)}/{len(rs)} | {min(pt):,}-{max(pt):,} | - | - | - | {st.median(rt):,.0f} | {bad} |")

    print("\n**Refused or failed attempts** (each attempt is logged, including retried ones)\n")
    if not refusals:
        print("None.")
    else:
        agg = defaultdict(int)
        for (s, t, status, body) in refusals:
            agg[(s, status, body)] += 1
        print("| size | HTTP status | count | body or exception (first 160 chars) |")
        print("|---|---|---|---|")
        for (s, status, body), n in sorted(agg.items(), key=lambda x: (x[0][0], str(x[0][1]))):
            print(f"| {size_label(s)} | {status} | {n} | `{body}` |")


NTASKS = {"N1": "heading lookup", "N2": "two-step citation chain", "N3": "phrase enumeration", "N4": "absence"}


def api_table(recs, sizes, first_task):
    print("| size | requests ok/total | prompt_tokens (min-max) | cached_tokens seen | latency s, first request on a corpus (median) | latency s, later requests (median, max) | reasoning tokens (median) | answers that failed to parse |")
    print("|---|---|---|---|---|---|---|---|")
    for s in sizes:
        rs = [r for r in recs if r["unit"]["target_tokens"] == s]
        oks = [r for r in rs if r["ok"]]
        if not oks:
            print(f"| {size_label(s)} | 0/{len(rs)} | - | - | - | - | - | - |")
            continue
        pt = [r["usage"]["prompt_tokens"] for r in oks]
        cached = [(r["usage"].get("prompt_tokens_details") or {}).get("cached_tokens") or 0 for r in oks]
        cold = [r["latency_s"] for r in oks if r["task"] == first_task] or [0]
        warm = [r["latency_s"] for r in oks if r["task"] != first_task] or [0]
        rt = [(r["usage"].get("completion_tokens_details") or {}).get("reasoning_tokens") or 0 for r in oks]
        bad = sum(not r["grade"]["parsed"] for r in oks)
        print(f"| {size_label(s)} | {len(oks)}/{len(rs)} | {min(pt):,}-{max(pt):,} | {sum(c > 0 for c in cached)}/{len(oks)} (max {max(cached):,}) | "
              f"{st.median(cold):.0f} | {st.median(warm):.0f}, {max(warm):.0f} | {st.median(rt):,.0f} | {bad} |")


def refusal_table(refusals):
    print("\n**Refused or failed attempts** (each attempt is logged, including retried ones)\n")
    if not refusals:
        print("None.")
        return
    agg = defaultdict(int)
    for (s, t, status, body) in refusals:
        agg[(s, status, body)] += 1
    print("| size | HTTP status | count | body or exception (first 160 chars) |")
    print("|---|---|---|---|")
    for (s, status, body), n in sorted(agg.items(), key=lambda x: (x[0][0], str(x[0][1]))):
        print(f"| {size_label(s)} | {status} | {n} | `{body}` |")


def main_natural(paths, effort="high"):
    recs, refusals = load(paths)
    recs = [r for r in recs if r["effort"] == effort]
    sizes = sorted({r["unit"]["target_tokens"] for r in recs})
    by = defaultdict(list)
    for r in recs:
        if r["ok"]:
            by[(r["unit"]["target_tokens"], r["task"])].append(r)
    print(f"## A. Real statutory text: score by context size and task (reasoning effort `{effort}`)\n")
    print("Each cell: mean over independent excerpts (min-max, number of runs). N1/N2 are accuracy; N3/N4 are F1.\n")
    print("| task | " + " | ".join(size_label(s) for s in sizes) + " |")
    print("|---|" + "---|" * len(sizes))
    for t, name in NTASKS.items():
        print(f"| {t} {name} | " + " | ".join(fmt([r["grade"]["primary"] for r in by[(s, t)]]) for s in sizes) + " |")
    print("\n## B. Score by position of the evidence (fifths of the text, pooled over runs)\n")
    for task, title in (("N1", "N1 heading lookup: heading correct"), ("N2", "N2 two-step chain: heading of the cited section correct (position of the citing section)"),
                        ("N3", "N3 phrase enumeration: sections containing the phrase that were found (recall)"),
                        ("N4", "N4 absence: listed numbers that do exist and were correctly left out")):
        print(f"**{title}**\n")
        print("| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |")
        print("|---|---|---|---|---|---|")
        for s in sizes:
            cells = defaultdict(lambda: [0, 0])
            for r in by[(s, task)]:
                for i in r["grade"]["items"]:
                    cells[i["band"]][0] += bool(i["ok"])
                    cells[i["band"]][1] += 1
            print(f"| {size_label(s)} | " + " | ".join(f"{cells[b][0]}/{cells[b][1]}" if cells[b][1] else "-" for b in range(5)) + " |")
        print()
    print("**Detail (pooled over runs)**\n")
    print("| size | N2 step 1 (which section is cited first) | N2 final | N3 precision | N3 recall | N4 precision | N4 recall |")
    print("|---|---|---|---|---|---|---|")
    for s in sizes:
        items = [i for r in by[(s, "N2")] for i in r["grade"]["items"]]
        def m(task, f):
            xs = [r["grade"][f] for r in by[(s, task)]]
            return f"{100 * st.mean(xs):.0f}%" if xs else "-"
        n2 = f"{sum(i['hop1'] for i in items)}/{len(items)} | {sum(i['ok'] for i in items)}/{len(items)}" if items else "- | -"
        print(f"| {size_label(s)} | {n2} | {m('N3', 'precision')} | {m('N3', 'recall')} | {m('N4', 'precision')} | {m('N4', 'recall')} |")
    print("\n## C. What the API reported\n")
    api_table(recs, sizes, "N1")
    garbled = []
    for r in recs:
        if r["ok"] and r["task"] in ("N1", "N2"):
            try:
                vals = [str(v) for a in json.loads(r["content"]).get("answers", []) for k, v in a.items() if "heading" in k]
            except (json.JSONDecodeError, AttributeError):
                continue
            if sum("_" in v for v in vals) >= 3:
                garbled.append(f"{size_label(r['unit']['target_tokens'])} run {r['unit']['run']} {r['task']} (scored {100 * r['grade']['primary']:.0f}%)")
    n12 = sum(1 for r in recs if r["ok"] and r["task"] in ("N1", "N2"))
    print(f"\n**Replies with corrupted text** (letters dropped and underscores inserted inside the headings it copied, e.g. "
          f"`Taxatio_n of holders of regular i_nterests`): {len(garbled)} of {n12} lookup and chain replies"
          + (": " + "; ".join(garbled) + ". They are scored as returned." if garbled else "."))
    refusal_table(refusals)


if __name__ == "__main__":
    args = sys.argv[1:]
    if args and args[0] == "--natural":
        main_natural(args[1:] or [str(HERE / "results" / "raw" / "probe_natural.jsonl")])
    else:
        main(args or [str(HERE / "results" / "raw" / "probe.jsonl")])
