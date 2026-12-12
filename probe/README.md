# Size probe

Run before the task was chosen, to find out how far Savant's reading holds up in one request. It is the reason the
experiment uses a 1.7M-token repository and not a 3.5M-token one.

Model `subq-savant-1.4`, `reasoning_effort: high`, temperature fixed by the API. Four sizes (0.5M, 1M, 2M and 3.5M
tokens) and five runs per cell; every run is a different excerpt or archive (seeded), so a cell's spread is spread
over inputs as well as over samples.

## Two haystacks

**Real text** (`natural.py`). Titles 26 and 42 of the United States Code, release point 119-154 (public domain),
downloaded and hash-checked by the script. Section numbers are replaced by random five-digit numbers so the model
cannot answer from memory of the real Code; everything else is the statutory text.

| task | question | what it tests |
|---|---|---|
| N1 | the heading of each of 30 given sections, six from each fifth of the text | finding one place, by position |
| N2 | for each of up to 20 given sections: the first section it cites, and that section's heading | two dependent steps |
| N3 | every section that contains a given phrase (8 to 30 of them) | a global count |
| N4 | which of 40 listed section numbers (12 made up) are not in the document | absence |

**Look-alike records** (`world.py`). A seeded archive of personnel records that all look the same, so a planted
fact does not stand out from its neighbours. T1 lookup, T2 two-step chain, T3 enumeration, T4 absence and T5
contradiction (records about the same person that disagree, far apart). This is the harder haystack by design.

## What it found

- **Real text holds to 2M.** Heading lookup is 100% at 1M and 2M and 99% at 3.5M, with no position falling off. The
  two-step citation chain is 90-96% up to 2M and drops to 75% at 3.5M, losing most in the middle of the text (12/20
  in the 40-60% fifth). Absence scores 60-98% by size; the low runs are 4 of 20 replies that listed nothing
  (scored 0), not wrong numbers.
- **Enumeration is weak at every size.** Finding every section that contains a phrase scores 36-65% F1, with recall
  at 28-49% and precision at 58-100%: Savant misses more true sections than it invents, and 4 of the 20 runs
  returned an empty list.
- **Look-alike records break early.** Lookup falls from 92% at 0.5M to 33% at 2M and 13% at 3.5M; the two-step chain
  from 66% to 12% at 1M and 0% at 3.5M. Contradictions between distant records are almost never found (4-18% F1)
  at any size.
- **The API itself was steady.** All 180 requests returned an answer; two 429s (tokens per minute) and one read
  timeout were retried; one reply at 0.5M came back with corrupted heading text and is scored as returned.

So the experiment uses a real codebase of about 1.7M tokens, inside the range where reading held, and a question
whose answer is spread across the whole of it.

## Tables

Both are generated from the raw records and checked by `../reproduce.sh` (and by the public CI run):

- [`results/table_real_text.md`](results/table_real_text.md): real text, score by size and task, by position of the
  evidence (fifths of the text), and what the API reported (prompt tokens, latency, cached tokens, refusals, replies
  with corrupted text).
- [`results/table_synthetic.md`](results/table_synthetic.md): the same for the look-alike records.

`results/raw/*.jsonl` hold every request as sent and returned, `usage` object included. `probe_v0_keyorder.jsonl` is
an earlier run whose structured answers were mis-read (the API returns JSON keys in alphabetical order); it is kept
and not scored.

## Reproduce

```
python report.py --natural      # real-text table from the raw records
python report.py                # look-alike table
SUBQ_API_KEY=... ./run.sh       # repeat the requests (about 70M input tokens)
```
