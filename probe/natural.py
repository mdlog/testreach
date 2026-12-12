"""Second haystack for the depth probe: real statutory text instead of look-alike records.

Source: Titles 26 and 42 of the United States Code (public domain), release point 119-154, as
published by the Office of the Law Revision Counsel. Only the statutory text is used;
editorial notes and footnotes are dropped.

Section numbers are replaced by random five-digit numbers (headers and "section N"
citations alike), so that a model cannot answer from what it remembers of the real
tax code. Every answer key is computed from the rendered text itself.

  N1 lookup          heading of a given section                     (recall by position)
  N2 two-step chain  first section cited by A -> that section's heading
  N3 enumeration     every section containing a given phrase        (global count)
  N4 absence         which listed section numbers are not in the document
"""
from __future__ import annotations

import hashlib
import random
import re
import xml.etree.ElementTree as ET
from functools import lru_cache
from pathlib import Path

from world import N_BANDS, World, _obj, _schema, S, band_of

NS = "{http://xml.house.gov/schemas/uslm/1.0}"
HERE = Path(__file__).resolve().parent
USC = HERE / ".cache" / "uscode"
BASE_URL = "https://uscode.house.gov/download/releasepoints/us/pl/119/154/"
# Title 26 first, then Title 42, each in its published order. Title 26 alone is about 2.2M tokens, so the
# 3.5M cell runs on into Title 42. (title, zip at the release point, sha256 of the zip, XML file inside it)
SOURCES = [("26", "xml_usc26@119-154.zip", "c34378ca29f93817213ee7fcf550b09cdb74096da4ba3e059c6b7c5dce2da605", "usc26.xml"),
           ("42", "xml_usc42@119-154.zip", "0727cf35d5ef5f6520b1c15f3bdb70c9feb9b17eb12f37b36be67c566948423f", "usc42.xml")]
TITLES = [(t, USC / xml) for t, _, _, xml in SOURCES]


def fetch() -> None:
    """Downloads the two titles at the pinned release point if they are not there, and checks the zips' hashes."""
    import io
    import urllib.request
    import zipfile
    USC.mkdir(parents=True, exist_ok=True)
    for title, name, sha, xml in SOURCES:
        if (USC / xml).exists():
            continue
        req = urllib.request.Request(BASE_URL + name, headers={"User-Agent": "Mozilla/5.0 (probe reproduction)"})
        with urllib.request.urlopen(req, timeout=300) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != sha:
            raise SystemExit(f"Title {title}: the downloaded zip does not have the pinned sha256")
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            (USC / xml).write_bytes(z.read(xml))


SYSTEM_N = (
    "You answer questions about the statutory document supplied by the user. "
    "Use only what the document says. Reply with JSON that matches the requested schema and nothing else."
)

SCHEMAS_N = {
    "N1": _schema("headings", {"answers": {"type": "array", "items": _obj({"a_section": S, "b_heading": S})}}),
    "N2": _schema("chain", {"answers": {"type": "array", "items": _obj(
        {"a_section": S, "b_first_cited_section": S, "c_heading_of_cited_section": S})}}),
    "N3": _schema("enumeration", {"sections": {"type": "array", "items": S}}),
    "N4": _schema("absence", {"missing": {"type": "array", "items": S}}),
}

PHRASES = [
    "controlled group", "applicable federal rate", "passive activity", "foreign tax credit", "real estate investment trust",
    "regulated investment company", "net operating loss", "alternative minimum tax", "installment method", "wash sale",
    "personal holding company", "accumulated earnings", "possession of the United States", "Indian tribal government",
    "low-income housing", "energy property", "black lung", "railroad retirement", "self-employment income",
    "life insurance company", "mutual savings bank", "common trust fund", "small business corporation",
    "disqualified person", "private foundation", "excess benefit", "unrelated business", "political organization",
    "employee stock ownership plan", "cafeteria plan", "dependent care", "educational assistance", "moving expenses",
    "foreign earned income", "Puerto Rico", "Virgin Islands", "American Samoa", "vessel", "aircraft", "timber",
    "geothermal", "wagering", "firearms", "distilled spirits", "tobacco products", "vaccine", "cooperative",
    "household", "alimony", "straddle", "annuity contract", "church plan", "partnership interest", "bankruptcy",
    "controlled foreign corporation", "qualified mortgage", "student loan", "disaster area", "charitable remainder",
]

BLOCK = {"subsection", "paragraph", "subparagraph", "clause", "subclause", "item", "subitem", "continuation", "chapeau", "p"}
SKIP = {"notes", "note", "sourceCredit"}


def _render(el) -> str:
    out: list[str] = []

    def rec(e):
        tag = e.tag.replace(NS, "")
        if tag in SKIP or (tag == "ref" and e.get("class") == "footnoteRef"):
            if e.tail:
                out.append(e.tail)
            return
        if tag in BLOCK:
            out.append("\n")
        if e.text:
            out.append(e.text)
        for c in e:
            rec(c)
        if e.tail:
            out.append(e.tail)

    for c in el:
        t = c.tag.replace(NS, "")
        if t in ("num", "heading"):
            continue
        rec(c)
    s = "".join(out)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r" ?\n ?", "\n", s)
    return re.sub(r"\n{2,}", "\n", s).strip()


@lru_cache(maxsize=1)
def load_sections() -> tuple:
    """((title, real number), heading, statutory text) for every section that still has text, in document order."""
    fetch()
    secs = []
    for title, path in TITLES:
        root = ET.parse(path).getroot()
        prefix = f"/us/usc/t{title}/s"
        for e in root.iter(NS + "section"):
            ident = e.get("identifier") or ""
            if not ident.startswith(prefix):
                continue
            num = ident.rsplit("/s", 1)[1]
            h = e.find(NS + "heading")
            heading = " ".join("".join(h.itertext()).split()).rstrip(".") if h is not None else ""
            body = _render(e)
            if len(body) < 400 or not heading or re.match(r"(?i)(repealed|omitted|transferred|renumbered)", heading):
                continue
            secs.append(((title, num), heading, body))
        del root
    return tuple(secs)


def _norm_heading(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


CITE = re.compile(r"\bsection (\d+[A-Z]*(?:[–-]\d+)?)\b")
EXTERNAL = re.compile(r"^.{0,90}?\bof (the|such|title|Public|that)\b")  # "section 203 of the Social Security Act"


def build_world_natural(target_tokens: int, seed: int, chars_per_token: float) -> World:
    rng = random.Random(seed)
    secs = load_sections()
    want = int(target_tokens * chars_per_token)
    sizes = [len(h) + len(b) + 12 for (_, h, b) in secs]
    total_all = sum(sizes)
    if want >= total_all * 0.97:
        lo, hi = 0, len(secs)
    else:
        # contiguous excerpt starting at a random section
        starts = [i for i in range(len(secs)) if sum(sizes[i:]) >= want]
        lo = rng.choice(starts)
        hi, acc = lo, 0
        while hi < len(secs) and acc < want:
            acc += sizes[hi]
            hi += 1
    chosen = secs[lo:hi]
    n = len(chosen)

    new_nums = rng.sample(range(10000, 100000), n)
    remap = {real: str(new) for (real, _, _), new in zip(chosen, new_nums)}
    used_nums = set(remap.values())

    def rewrite(body: str, title: str) -> str:
        # a "section N" citation points into the citing section's own title; if that section is inside the
        # excerpt it gets the new number, otherwise it is left as it is
        return CITE.sub(lambda m: f"section {remap[(title, m.group(1))]}" if (title, m.group(1)) in remap else m.group(0), body)

    parts, offs, bodies = [], [], []
    cur = 0
    for (real, heading, body) in chosen:
        b = rewrite(body, real[0])
        t = f"§ {remap[real]}. {heading}\n{b}\n"
        offs.append(cur)
        parts.append(t)
        bodies.append(b)
        cur += len(t) + 1
    text = "\n".join(parts)
    total = len(text)
    num = [remap[r] for (r, _, _) in chosen]
    heading = [h for (_, h, _) in chosen]
    idx_of = {x: i for i, x in enumerate(num)}

    def fb(i: int) -> dict:
        f = offs[i] / total
        return {"frac": round(f, 4), "band": band_of(f)}

    def in_band(b: int) -> list[int]:
        return [i for i in range(n) if fb(i)["band"] == b]

    # headings that identify one section only
    hcount: dict[str, int] = {}
    for h in heading:
        hcount[_norm_heading(h)] = hcount.get(_norm_heading(h), 0) + 1
    unique_h = [hcount[_norm_heading(h)] == 1 and len(h.split()) >= 3 for h in heading]

    q: dict[str, str] = {}
    key: dict[str, dict] = {}
    used: set[int] = set()

    def take(pool: list[int], k: int) -> list[int]:
        pool = [i for i in pool if i not in used]
        rng.shuffle(pool)
        out = pool[:k]
        used.update(out)
        return out

    # N1
    look = [i for b in range(N_BANDS) for i in take([i for i in in_band(b) if unique_h[i]], 6)]
    order = look[:]
    rng.shuffle(order)
    q["N1"] = ("QUESTION. For each section number below, give the heading of that section exactly as it appears in the "
               'document. If the document has no such section, answer "UNKNOWN".\nSection numbers: ' + ", ".join(num[i] for i in order))
    key["N1"] = {"items": {num[i]: {"heading": heading[i], **fb(i)} for i in look}}

    # N2: first in-excerpt citation of the form "section N" in A's text, not a citation to another act
    chains = []
    for b in range(N_BANDS):
        cands = []
        for i in in_band(b):
            if i in used:
                continue
            for m in CITE.finditer(bodies[i]):
                tail = bodies[i][m.end():m.end() + 100]
                if EXTERNAL.match(tail):
                    break  # first citation is to another law: ambiguous for a reader, skip this section
                j = idx_of.get(m.group(1))
                if j is None or j == i or not unique_h[j]:
                    break
                cands.append((i, j))
                break
        rng.shuffle(cands)
        for (i, j) in cands[:4]:
            used.add(i)
            chains.append((i, j))
    order2 = chains[:]
    rng.shuffle(order2)
    q["N2"] = ("QUESTION. For each section number below: (1) read that section and find the first place where its text cites "
               'another section of this document in the form "section N"; (2) go to that cited section and report its heading. '
               'Give the cited section number and its heading. Use "UNKNOWN" for anything you cannot find.\nSection numbers: '
               + ", ".join(num[i] for (i, _) in order2))
    key["N2"] = {"items": {num[i]: {"cited": num[j], "heading": heading[j], "band": fb(i)["band"],
                                    "fracs": [fb(i)["frac"], fb(j)["frac"]]} for (i, j) in chains}}

    # N3: a phrase that occurs in 8-30 sections of this excerpt
    lowered = [(heading[i] + "\n" + bodies[i]).lower() for i in range(n)]
    opts = []
    for ph in PHRASES:
        hits = [i for i in range(n) if ph.lower() in lowered[i]]
        if 8 <= len(hits) <= 30:
            opts.append((ph, hits))
    if not opts:  # fall back to the phrase closest to that range
        allp = [(ph, [i for i in range(n) if ph.lower() in lowered[i]]) for ph in PHRASES]
        opts = [min((p for p in allp if p[1]), key=lambda p: abs(len(p[1]) - 15))]
    phrase, hits = rng.choice(opts)
    q["N3"] = (f'QUESTION. List the number of every section of the document whose heading or text contains the phrase "{phrase}" '
               "(any capitalization). Include every such section and no others.")
    key["N3"] = {"phrase": phrase, "items": {num[i]: fb(i) for i in hits}}

    # N4
    present = [i for b in range(N_BANDS) for i in take(in_band(b), 6 if b < 3 else 5)]
    absent: list[str] = []
    while len(absent) < 12:
        s = str(rng.randrange(10000, 100000))
        if s not in used_nums and s not in absent:
            absent.append(s)
    listed = [num[i] for i in present] + absent
    rng.shuffle(listed)
    q["N4"] = ("QUESTION. Some of the section numbers below are not sections of this document (no section header carries that "
               "number). List exactly those numbers.\nSection numbers: " + ", ".join(listed))
    key["N4"] = {"absent": sorted(absent), "present": {num[i]: fb(i) for i in present}}

    w = World(seed=seed, n_staff=n, text=text, sha256=hashlib.sha256(text.encode()).hexdigest(), questions=q, key=key, n_records=n)
    return w


def user_message_natural(world: World, task: str) -> str:
    return (f"UNITED STATES CODE (excerpt of {world.n_records} sections; section numbers are specific to this document)\n"
            f"<document>\n{world.text}\n</document>\n\n" + world.questions[task])


def grade_natural(task: str, key: dict, content: str) -> dict:
    from score import _prf, parse
    obj = parse(content)
    parsed = isinstance(obj, dict)
    obj = obj if parsed else {}
    num = lambda x: re.sub(r"[^0-9A-Za-z–-]", "", str(x).replace("§", "").replace("section", "").replace("Section", ""))
    if task == "N1":
        got = {num(a.get("a_section")): a for a in obj.get("answers", []) if isinstance(a, dict)}
        items = [{"id": s, "band": k["band"], "frac": k["frac"],
                  "ok": _norm_heading(got.get(s, {}).get("b_heading", "")) == _norm_heading(k["heading"])} for s, k in key["items"].items()]
        return {"parsed": parsed, "primary": sum(i["ok"] for i in items) / max(1, len(items)), "metric": "accuracy", "items": items}
    if task == "N2":
        got = {num(a.get("a_section")): a for a in obj.get("answers", []) if isinstance(a, dict)}
        items = []
        for s, k in key["items"].items():
            a = got.get(s, {})
            items.append({"id": s, "kind": "band", "band": k["band"], "fracs": k["fracs"],
                          "hop1": num(a.get("b_first_cited_section")) == k["cited"], "hop2": True,
                          "ok": _norm_heading(a.get("c_heading_of_cited_section", "")) == _norm_heading(k["heading"])})
        return {"parsed": parsed, "primary": sum(i["ok"] for i in items) / max(1, len(items)), "metric": "accuracy", "items": items}
    if task == "N3":
        pred = {num(x) for x in obj.get("sections", [])}
        truth = set(key["items"])
        items = [{"id": s, "band": k["band"], "frac": k["frac"], "ok": s in pred} for s, k in key["items"].items()]
        m = _prf(pred, truth)
        return {"parsed": parsed, "primary": m["f1"], "metric": "f1", "items": items, **m, "count_exact": len(pred) == len(truth)}
    if task == "N4":
        pred = {num(x) for x in obj.get("missing", [])}
        truth = set(key["absent"])
        items = [{"id": s, "band": k["band"], "frac": k["frac"], "ok": s not in pred} for s, k in key["present"].items()]
        m = _prf(pred, truth)
        return {"parsed": parsed, "primary": m["f1"], "metric": "f1", "items": items, **m}
    raise ValueError(task)


if __name__ == "__main__":
    import sys
    secs = load_sections()
    print("sections with text:", len(secs), "chars:", sum(len(b) for _, _, b in secs))
    w = build_world_natural(int(sys.argv[1]) if len(sys.argv) > 1 else 500_000, 11, 4.0)
    print(w.text[:900])
    print("...\nexcerpt sections", w.n_records, "chars", len(w.text))
    for t in ("N1", "N2", "N3", "N4"):
        print("\n", t, w.questions[t][:330])
    print("\nN2 key sample:", list(w.key["N2"]["items"].items())[:3], "n chains", len(w.key["N2"]["items"]))
    print("N3 phrase:", w.key["N3"]["phrase"], "hits", len(w.key["N3"]["items"]))
