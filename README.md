# testreach

**Which test files execute this function?** Savant reads all of networkx 3.4.2 (566 files, tests included,
about 1.73M prompt tokens) in one request and names them. The answer is scored against what the test suite really
executed, recorded per test with coverage.py. The same questions go to the same model in four other ways: retrieval
into 128K, map-reduce over ~100K windows (two settings), a search agent that never sees more than 128K at once, and no
source at all.

<!-- result:start -->
**Status: the registered runs are in progress.** The result paragraph and the table below are filled in from
`results/` when they finish.
<!-- result:end -->

<!-- table:start (written by testreach.readme from results/table.md) -->
<!-- table:end -->

The full table, with recall split by kind of function, every API usage figure and the decision rule applied, is
[`results/table.md`](results/table.md). It is recomputed from the raw records by `./reproduce.sh` and by the
[public CI run](https://github.com/mdlog/testreach/actions/workflows/reproduce.yml).

## How Savant is used

- **Model:** `subq-savant-1.4` (the versioned id), `reasoning_effort: high`, `max_tokens: 48000`, structured output
  with a strict JSON schema, temperature fixed by the API.
- **One request holds the whole repository:** the 566 `.py` files in path order, each under a `=== path ===` heading,
  then the task and two functions. The repository prefix is identical in every request and sent with a
  `prompt_cache_key`, so after the first request it is served from cache (`usage.prompt_tokens_details.cached_tokens`
  is in every record).
- **Savant is also the reader in every comparison arm**, so the comparison is about how the text reaches the model,
  not which model reads it.
- **Rate limits shape the harness:** Savant allows 10 requests and 5M input tokens in flight at once. A cross-process
  limiter (`testreach/savant.py`) keeps every arm inside those limits, retries 429 and 5xx with backoff, and logs every
  attempt.

## The experiment

Written down and pushed before the first registered request: [`PREREGISTRATION.md`](PREREGISTRATION.md) (corpus, how
the key is built, how the 48 functions were drawn, the arms, the scoring rule and the decision rule, with every pilot
number that was seen first). The search-agent arm was added afterwards in a dated addendum, before its own first
request.

- **Answer key:** `pytest --cov=networkx --cov-context=test` over the whole networkx suite (5,492 tests). A test file
  is in a function's key if one of its tests ran a line of the function's body. Recorded three times; the two functions
  whose key changed between recordings were excluded. The CI run rebuilds the key on GitHub's machine and checks it.
- **Questions:** 48 functions drawn with a fixed seed, 16 public functions, 16 private helpers, 16 methods; 286
  (function, test file) pairs, 186 of them in test files that never mention the function's name.
- **Score:** precision and recall of the named test files against the key, F1 per function, averaged; three runs per
  arm.

**Timing, from GitHub's side:** the CI run for the registration commit was created at 12:16:17 UTC on 12 December;
the first registered request was sent at 12:16:25 UTC (`attempts[].t_start` in `results/raw/mapreduce8.jsonl`).

### Deviations

- **Search-agent arm added** after registration, in the dated addendum (`8f5f0b7`, committed 14:04:49 UTC). The
  same command pushed it, read `main` back from GitHub's API, and only then started the arm; the first agent request
  was sent at 14:04:53 UTC. GitHub's own record of the push, the commit's CI run, is stamped 14:04:54 UTC, one second
  after that request.
- **Queueing changed during the runs** (`1f26b9b`, 12:36 UTC): short requests may now pass a large one that is
  waiting for room under the 5M-token limit. Only the order in which requests leave changed, not what they contain.
  The arms then running were stopped and restarted to pick it up; requests in flight at that moment got no response and
  left no record, and were sent again.
- **Nothing else.** `git diff 07cf7f8 HEAD -- testreach/score.py` shows the scoring of the registered arms unchanged;
  the additions only report the agent and keep its step records out of the request counts.

## Before choosing the task: a size probe

[`probe/`](probe/) measured Savant at 0.5M, 1M, 2M and 3.5M tokens, five runs per cell, on real statutory text and on
look-alike records: lookups, two-step chains, enumeration, absence and contradictions, by position. That is why the
corpus is a 1.7M-token repository and not a larger one. Its tables and raw records are in the folder.

## Reproduce

```
git clone https://github.com/mdlog/testreach && cd testreach && ./reproduce.sh
```

No API key needed: it fetches networkx at the pinned commit, runs its test suite with per-test coverage (about five
minutes), rebuilds the key and checks it against the committed key, re-draws the 48 functions from the seed, re-scores
every committed API record and checks that `results/table.md` and this README's table are exactly what comes out, and
rebuilds the probe tables. `SUBQ_API_KEY=... ./reproduce.sh --live` repeats every request with your own key.

Ask about any function yourself:

```
SUBQ_API_KEY=... python -m testreach.ask "networkx/algorithms/flow/preflowpush.py::preflow_push_impl"
```

## What this does not show

- networkx is public and Savant has seen it. The no-source arm measures how much that alone explains.
- The key is what ran on one platform with one set of package versions (pinned in `key/requirements.txt`).
- "Never names it" is a proxy for indirect reach (the name does not occur as a word in the test file), not a call-graph
  distance.

## Layout

| path | what |
|---|---|
| `PREREGISTRATION.md` | the plan, fixed before the runs, and the addendum |
| `testreach/` | harness: corpus, key builder, question draw, the arms (`arms.py`, `agent.py`), runner, scorer |
| `key/` | the answer key from coverage, the stable-id list, the pinned test environment |
| `questions/registered.json` | the 48 registered functions |
| `results/raw/` | every registered request as sent and as returned, `usage` object included |
| `results/table.md`, `results/scores.json` | what the scorer computes from `results/raw/` |
| `pilot/` | every request made before registration |
| `probe/` | the size probe, with its raw records |
| `demo/` | the demo video, rendered from one real run (`demo/take.json`) and `results/scores.json` |

networkx is BSD-3-Clause; see [NOTICE](NOTICE). This repository's own code is MIT.
