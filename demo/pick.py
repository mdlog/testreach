"""Picks the function the demo asks about, by a rule fixed before the demo run: shuffle the eligible functions that are
neither registered nor piloted with seed 20261213 and take the first. It is not chosen for a good result.

  python demo/pick.py
"""
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from testreach import corpus, questions as Q  # noqa: E402

reg = {q["id"] for q in Q.load()}
pool = sorted((x for x in Q.candidates(corpus.fetch()) if x["id"] not in reg), key=lambda x: x["id"])
random.Random(Q.SEED + 1).shuffle(pool)
print(pool[0]["id"])
