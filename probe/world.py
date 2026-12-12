"""Deterministic synthetic archive for probing a long-context model.

One archive = N personnel records that all look alike, so a planted fact is not
stylistically different from its distractors. From one seeded archive we derive
five tasks, each with an exact answer key and the position of every piece of
evidence:

  T1 lookup         find one record among N             (recall by position)
  T2 two-step chain staff -> manager -> manager's code   (multi-step reasoning)
  T3 enumeration    list every record with a rare tag    (global count)
  T4 absence        which listed ids have no record      (absence)
  T5 contradiction  ids whose two records disagree       (distant contradiction)

Positions are reported as the fraction of the archive (by characters) that
precedes the record, bucketed into fifths (band 0 = first 20%).
"""
from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass

FIRST = (
    "Orla Mara Idris Tobias Wren Callum Sunniva Pavel Ines Dorian Halle Marek Anouk Silas Greta Rafi "
    "Lucan Petra Nikhil Yara Corin Elsbeth Osric Thea Bram Linnea Kofi Maren Jonah Saskia Emil Vesna "
    "Tariq Odile Fenn Mireille Anselm Rosalind Hakon Zofia Darius Lotte Ignace Priya Soren Maud Leif "
    "Calla Rowan Estelle Viktor Naima Alden Brigid Cyrus Dalia Evander Freya Gideon Hana Ivo Jessamy "
    "Kasper Liesel Matteo Noor Oswin Paloma Quentin Runa Stellan Talia Ulric Vera Wystan Xenia Yusuf Zelda"
).split()
LAST = (
    "Vance Okafor Lindqvist Marchetti Abara Thackeray Voss Hargreave Nakamura Delacroix Brandt Oyelaran "
    "Castellan Whitlock Petrov Sandoval Achterberg Kimura Fairweather Osei Rahman Novak Ellery Dunmore "
    "Kowalski Iyer Halloran Beaumont Stroud Nwosu Calloway Ferreira Lang Mbeki Tennant Arkwright Suzuki "
    "Holloway Varga Quillon Ashdown Reyes Lindgren Okonkwo Pemberton Sato Greaves Moreau Yilmaz Carrow "
    "Bexley Adeyemi Thorne Volkov Marlowe Ishikawa Penhale Duarte Sorensen Eze Hawtrey Banerjee Lockwood "
    "Vidal Strand Amadi Coombe Tanaka Rookwood Salazar Wickham Dlamini Fenwick Morales Hale Obi Kato Underhill Pinto"
).split()
DEPOTS = (
    "Kestrel Marlow Tidewater Ashgrove Fernhill Copperfield Dunmere Larkspur Highmoor Redcliff Saltmarsh "
    "Elmstead Northgate Quarry Riverside Thornbury Wexcombe Harrowgate Millbrook Oakhaven Pinecrest "
    "Stonebridge Underwood Westfall Yarrow Bramblewick Cinderford Dovecote Eastmere Foxhollow Greywater "
    "Ironvale Juniper Kingsmead Lowfield Moorgate Netherby Orchard Penrose Rookhurst"
).split()
RARE_CERTS = ["Halden-II", "Halden-III", "Halden-IV", "Corbel-II", "Corbel-III", "Tarn-I", "Tarn-III", "Wexley-II"]
TARGET_CERT = "Halden-III"

TEMPLATES = [
    "Record {rec}. {name} holds staff number {sid} and works out of the {depot} depot. Access code on file: {code}. Line manager: {mgr}. Certification: {cert}.",
    "Entry {rec}: staff number {sid} belongs to {name}, based at {depot} depot, reporting to {mgr}. The access code registered for this person is {code}; certification status is {cert}.",
    "{name} ({sid}) - depot {depot}; reports to {mgr}; access code {code}; certification {cert}. Filed as record {rec}.",
    "Personnel note {rec}. Staff number: {sid}. Name: {name}. Home depot: {depot}. Manager's staff number: {mgr}. Access code: {code}. Certification held: {cert}.",
    "As of record {rec}, {name}, whose staff number is {sid}, answers to {mgr} and is stationed at the {depot} depot. Their certification is {cert} and their access code is {code}.",
]

SYSTEM = (
    "You answer questions about the personnel records archive supplied by the user. "
    "Use only what the archive says. Reply with JSON that matches the requested schema and nothing else."
)

N_BANDS = 5
ALNUM = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _obj(props: dict) -> dict:
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def _schema(name: str, props: dict) -> dict:
    return {"type": "json_schema", "json_schema": {"name": name, "strict": True, "schema": _obj(props)}}


S = {"type": "string"}
# Field names are chosen so that alphabetical order equals the order a person would fill them in.
# In a first run Savant returned the keys of each object alphabetically ("code" before "staff"),
# which makes the model write the answer before the thing it is answering about; that run echoed
# the staff number into the code field for all 30 items (kept in results/raw/probe_v0_keyorder.jsonl).
SCHEMAS = {
    "T1": _schema("lookup", {"answers": {"type": "array", "items": _obj({"a_staff": S, "b_code": S})}}),
    "T2": _schema("chain", {"answers": {"type": "array", "items": _obj(
        {"a_staff": S, "b_manager": S, "c_second_manager": S, "d_code": S})}}),
    "T3": _schema("enumeration", {"staff": {"type": "array", "items": S}}),
    "T4": _schema("absence", {"missing": {"type": "array", "items": S}}),
    "T5": _schema("contradiction", {"conflicts": {"type": "array", "items": _obj(
        {"a_staff": S, "b_depot_one": S, "c_depot_two": S})}}),
}


@dataclass
class World:
    seed: int
    n_staff: int
    text: str            # the archive
    sha256: str
    questions: dict      # task -> question text (goes after the archive)
    key: dict            # task -> answer key with evidence positions
    n_records: int


def band_of(frac: float) -> int:
    return min(N_BANDS - 1, int(frac * N_BANDS))


def build_world(n_staff: int, seed: int) -> World:
    rng = random.Random(seed)
    n = n_staff
    assert n >= 400, "archive too small to plant every task"

    sid_nums = rng.sample(range(100000, 1000000), n)
    sid = [f"S-{x:06d}" for x in sid_nums]
    sid_set = set(sid)
    codes: list[str] = []
    seen: set[str] = set()
    while len(codes) < n:
        c = "".join(rng.choice(ALNUM) for _ in range(3)) + "-" + f"{rng.randrange(10000):04d}"
        if c not in seen:
            seen.add(c)
            codes.append(c)
    name = [f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(n)]
    depot = [rng.choice(DEPOTS) for _ in range(n)]
    cert = ["none"] * n
    mgr = [0] * n
    for i in range(n):
        j = rng.randrange(n - 1)
        mgr[i] = j if j < i else j + 1

    used: set[int] = set()

    def lo_hi(b: int) -> tuple[int, int]:
        return (b * n) // N_BANDS, ((b + 1) * n) // N_BANDS

    def pick(b: int, k: int, far_from: list[int] | None = None, min_gap: int = 0) -> list[int]:
        lo, hi = lo_hi(b)
        out: list[int] = []
        tries = 0
        while len(out) < k:
            tries += 1
            assert tries < 100000, "could not place planted records"
            i = rng.randrange(lo, hi)
            if i in used:
                continue
            if min_gap and any(abs(i - j) < min_gap for j in (far_from or []) + out):
                continue
            used.add(i)
            out.append(i)
        return out

    # --- T5: people with two records. 8 disagree on the depot, 8 agree. Half near, half far.
    dup_specs = []  # (staff idx, insert-before idx, conflict?, far?)
    for conflict in (True, False):
        for k in range(8):
            far = k % 2 == 0
            while True:
                i = rng.randrange(n)
                if i in used:
                    continue
                if far:
                    j = rng.randrange(n)
                    if abs(i - j) < int(0.40 * n):
                        continue
                else:
                    d = rng.randrange(int(0.02 * n), int(0.10 * n) + 1) * rng.choice((-1, 1))
                    j = i + d
                    if not (0 <= j < n):
                        continue
                used.add(i)
                dup_specs.append((i, j, conflict, far))
                break

    # --- T2: two-step chains a -> b -> c. 4 per band with all three records inside the band,
    #         plus 6 whose records sit in three different bands.
    chains = []  # (a, b, c, kind, band)
    gap = max(1, int(0.02 * n))
    for b in range(N_BANDS):
        for _ in range(4):
            a, bb, c = pick(b, 3, min_gap=gap)
            mgr[a], mgr[bb] = bb, c
            chains.append((a, bb, c, "band", b))
    for bands in [(0, 4, 2), (4, 0, 2), (1, 3, 0), (3, 1, 4), (2, 0, 4), (0, 2, 4)]:
        a = pick(bands[0], 1)[0]
        bb = pick(bands[1], 1)[0]
        c = pick(bands[2], 1)[0]
        mgr[a], mgr[bb] = bb, c
        chains.append((a, bb, c, "spread", -1))

    # --- T1: 6 lookups per band.
    lookups = [i for b in range(N_BANDS) for i in pick(b, 6)]

    # --- T3: the target certification on 15-25 people spread over all bands; other rare
    #         certifications as look-alike distractors.
    k_target = rng.randint(15, 25)
    per_band = [k_target // N_BANDS] * N_BANDS
    for b in rng.sample(range(N_BANDS), k_target % N_BANDS):
        per_band[b] += 1
    holders = [i for b in range(N_BANDS) for i in pick(b, per_band[b])]
    for i in holders:
        cert[i] = TARGET_CERT
    for other in RARE_CERTS:
        if other == TARGET_CERT:
            continue
        for _ in range(rng.randint(10, 20)):
            i = rng.randrange(n)
            if i not in used:
                used.add(i)
                cert[i] = other

    # --- T4: 28 listed ids that do have a record, 12 that do not (6 random, 6 one digit away
    #         from a real id).
    present = [i for b in range(N_BANDS) for i in pick(b, 6 if b < 3 else 5)]
    absent: list[str] = []
    while len(absent) < 6:
        s = f"S-{rng.randrange(100000, 1000000):06d}"
        if s not in sid_set and s not in absent:
            absent.append(s)
    while len(absent) < 12:
        base = sid[rng.randrange(n)]
        pos = rng.randrange(2, 8)
        digit = rng.choice([d for d in "0123456789" if d != base[pos]])
        s = base[:pos] + digit + base[pos + 1:]
        if s[2] != "0" and s not in sid_set and s not in absent:
            absent.append(s)

    # --- render
    inserts: dict[int, list[tuple[int, bool]]] = {}
    for (i, j, conflict, far) in dup_specs:
        inserts.setdefault(j, []).append((i, conflict))
    parts: list[str] = []
    offs_primary = [0] * n
    offs_dup: dict[int, int] = {}
    dup_depot: dict[int, str] = {}
    cur = 0
    rec = 0

    def emit(i: int, dep: str) -> int:
        nonlocal cur, rec
        rec += 1
        t = rng.choice(TEMPLATES).format(rec=f"{rec:06d}", name=name[i], sid=sid[i], depot=dep,
                                         code=codes[i], mgr=sid[mgr[i]], cert=cert[i])
        start = cur
        parts.append(t)
        cur += len(t) + 1
        return start

    for i in range(n):
        for (d, conflict) in inserts.get(i, []):
            dep = rng.choice([x for x in DEPOTS if x != depot[d]]) if conflict else depot[d]
            dup_depot[d] = dep
            offs_dup[d] = emit(d, dep)
        offs_primary[i] = emit(i, depot[i])
    text = "\n".join(parts)
    total = len(text)

    def frac(off: int) -> float:
        return off / total

    def fb(i: int) -> dict:
        f = frac(offs_primary[i])
        return {"frac": round(f, 4), "band": band_of(f)}

    # --- questions and keys (question order shuffled so it carries no position signal)
    q: dict[str, str] = {}
    key: dict[str, dict] = {}

    order = lookups[:]
    rng.shuffle(order)
    q["T1"] = (
        "QUESTION. For each staff number below, give the access code recorded for that person in the archive. "
        'If a staff number has no record, answer "UNKNOWN".\nStaff numbers: ' + ", ".join(sid[i] for i in order)
    )
    key["T1"] = {"items": {sid[i]: {"code": codes[i], **fb(i)} for i in lookups}}

    order = chains[:]
    rng.shuffle(order)
    q["T2"] = (
        "QUESTION. For each staff number below, follow two steps through the archive: (1) find that person's line "
        "manager; (2) find that manager's own line manager. Report both managers' staff numbers and the access code "
        'recorded for the second-level manager. Use "UNKNOWN" for anything you cannot find.\nStaff numbers: '
        + ", ".join(sid[a] for (a, _, _, _, _) in order)
    )
    key["T2"] = {"items": {
        sid[a]: {"manager": sid[b], "second_manager": sid[c], "code": codes[c], "kind": kind, "band": band,
                 "fracs": [fb(a)["frac"], fb(b)["frac"], fb(c)["frac"]]}
        for (a, b, c, kind, band) in chains}}

    q["T3"] = (
        f'QUESTION. List the staff number of every person in the archive whose certification is exactly "{TARGET_CERT}". '
        "Other certifications do not count. Include every such person and nobody else."
    )
    key["T3"] = {"items": {sid[i]: fb(i) for i in holders}}

    listed = [sid[i] for i in present] + absent
    rng.shuffle(listed)
    q["T4"] = (
        "QUESTION. Some of the staff numbers below are not the subject of any record in the archive. "
        "List exactly those staff numbers.\nStaff numbers: " + ", ".join(listed)
    )
    key["T4"] = {"absent": sorted(absent), "present": {sid[i]: fb(i) for i in present}}

    q["T5"] = (
        "QUESTION. A small number of people are the subject of two separate records. For some of them the two "
        "records agree; for others the two records name different depots. List every staff number whose two records "
        "name different depots, with both depot names."
    )
    key["T5"] = {
        "conflicts": {sid[i]: {"depots": sorted([depot[i], dup_depot[i]]), "far": far,
                               "fracs": [round(frac(offs_primary[i]), 4), round(frac(offs_dup[i]), 4)]}
                      for (i, j, conflict, far) in dup_specs if conflict},
        "agreeing": {sid[i]: {"far": far} for (i, j, conflict, far) in dup_specs if not conflict},
    }

    return World(seed=seed, n_staff=n, text=text, sha256=hashlib.sha256(text.encode()).hexdigest(),
                 questions=q, key=key, n_records=rec)


def user_message(world: World, task: str) -> str:
    return (
        f"PERSONNEL RECORDS ARCHIVE ({world.n_records} records)\n<archive>\n{world.text}\n</archive>\n\n"
        + world.questions[task]
    )


if __name__ == "__main__":
    import sys
    w = build_world(int(sys.argv[1]) if len(sys.argv) > 1 else 2000, 7)
    print(w.text[:700])
    print("...\nchars", len(w.text), "records", w.n_records, "chars/record", round(len(w.text) / w.n_records, 1))
    for t in ("T1", "T2", "T3", "T4", "T5"):
        print("\n", w.questions[t][:400])
