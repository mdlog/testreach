"""Grades a model answer against the archive's answer key. Pure functions, no I/O."""
from __future__ import annotations

import json


def _norm(s) -> str:
    return str(s).strip().upper()


def parse(content: str):
    if not content:
        return None
    s = content.strip()
    if s.startswith("```"):
        s = s.strip("`")
        s = s[s.find("{"):]
    try:
        return json.loads(s)
    except Exception:
        i, j = s.find("{"), s.rfind("}")
        if i >= 0 and j > i:
            try:
                return json.loads(s[i:j + 1])
            except Exception:
                return None
        return None


def _prf(pred: set, truth: set) -> dict:
    tp = len(pred & truth)
    p = tp / len(pred) if pred else (1.0 if not truth else 0.0)
    r = tp / len(truth) if truth else 1.0
    f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    return {"precision": round(p, 4), "recall": round(r, 4), "f1": round(f1, 4), "n_pred": len(pred), "n_truth": len(truth)}


def grade(task: str, key: dict, content: str) -> dict:
    """Returns {"parsed", "primary", "items": [...per-evidence outcomes with position...], ...}.
    An answer that does not parse scores zero on every item."""
    obj = parse(content)
    parsed = isinstance(obj, dict)
    obj = obj if parsed else {}

    if task == "T1":
        got = {_norm(a.get("a_staff")): _norm(a.get("b_code")) for a in obj.get("answers", []) if isinstance(a, dict)}
        items = [{"id": sid, "band": k["band"], "frac": k["frac"], "ok": got.get(sid) == _norm(k["code"])}
                 for sid, k in key["items"].items()]
        return {"parsed": parsed, "primary": sum(i["ok"] for i in items) / len(items), "metric": "accuracy", "items": items}

    if task == "T2":
        got = {_norm(a.get("a_staff")): a for a in obj.get("answers", []) if isinstance(a, dict)}
        items = []
        for sid, k in key["items"].items():
            a = got.get(sid, {})
            items.append({"id": sid, "kind": k["kind"], "band": k["band"], "fracs": k["fracs"],
                          "hop1": _norm(a.get("b_manager")) == k["manager"],
                          "hop2": _norm(a.get("c_second_manager")) == k["second_manager"],
                          "ok": _norm(a.get("d_code")) == _norm(k["code"])})
        return {"parsed": parsed, "primary": sum(i["ok"] for i in items) / len(items), "metric": "accuracy", "items": items}

    if task == "T3":
        pred = {_norm(x) for x in obj.get("staff", [])}
        truth = set(key["items"])
        items = [{"id": sid, "band": k["band"], "frac": k["frac"], "ok": sid in pred} for sid, k in key["items"].items()]
        m = _prf(pred, truth)
        return {"parsed": parsed, "primary": m["f1"], "metric": "f1", "items": items, **m,
                "count_exact": len(pred) == len(truth)}

    if task == "T4":
        pred = {_norm(x) for x in obj.get("missing", [])}
        truth = set(key["absent"])
        # per-position view: a present id wrongly called missing is a recall failure at that position
        items = [{"id": sid, "band": k["band"], "frac": k["frac"], "ok": sid not in pred} for sid, k in key["present"].items()]
        m = _prf(pred, truth)
        return {"parsed": parsed, "primary": m["f1"], "metric": "f1", "items": items, **m}

    if task == "T5":
        rows = [c for c in obj.get("conflicts", []) if isinstance(c, dict)]
        pred = {_norm(c.get("a_staff")) for c in rows}
        truth = set(key["conflicts"])
        depots = {_norm(c.get("a_staff")): sorted([str(c.get("b_depot_one", "")).strip(), str(c.get("c_depot_two", "")).strip()]) for c in rows}
        items = [{"id": sid, "far": k["far"], "fracs": k["fracs"], "ok": sid in pred,
                  "depots_ok": depots.get(sid) == k["depots"]} for sid, k in key["conflicts"].items()]
        m = _prf(pred, truth)
        return {"parsed": parsed, "primary": m["f1"], "metric": "f1", "items": items, **m,
                "agreeing_flagged": len(pred & set(key["agreeing"]))}

    raise ValueError(task)
