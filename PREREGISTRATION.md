# Pre-registration

Written and pushed before any registered request was sent. The commit that adds this file is the registration; the
runs in `results/raw/` all carry later timestamps. Anything done differently afterwards is listed under
"Deviations" in the README.

## The claim being tested

For the question "which test files execute this function?", Savant answers better when it is given the whole
repository in one request than when the same model is given (a) a retrieved window of at most 128,000 tokens or
(b) notes from a map-reduce pass over windows of about 100,000 tokens.

## Corpus

networkx 3.4.2, tag `networkx-3.4.2`, commit `2acf1590f82757c01a57b81b8c5dfb79e60aa416`. Every `.py` file under
`networkx/`, tests included: 566 files, 6,152,935 characters, 1,732,082 prompt tokens as counted by the API.
257 of the files are test files.

## Answer key

The key is not judged by a person or a model. The networkx test suite is run once with coverage.py recording one
context per test (`pytest --cov=networkx --cov-context=test`, pinned versions in `key/requirements.txt`; 5,492
tests passed, 59 skipped). A test file is in a function's key if at least one of its tests executed at least one
line of the function's body during the test's own run phase (not setup, teardown or import). `testreach/key.py`
builds it; `key/key.json` is the result for all 2,114 function definitions.

The recording was made three times. Two functions had a different key in one of the recordings and are excluded
(`key/stable.json` lists the ones that were identical).

## Questions

Eligible functions: executed by 2 to 40 test files, body of at least 4 lines, not a dunder method, an id that is
unique in the repository, identical key in all three recordings, not one of the 24 functions used in the pilot.
That leaves 471. From these, `testreach/questions.py` draws 16 public module-level functions, 16 private helpers
(leading underscore or nested) and 16 methods with seed 20261212, shuffles them and pairs them off in that order:
48 functions in 24 requests of two. `questions/registered.json` is the draw.

The 48 functions have 286 (function, test file) pairs to find. In 100 of them the test file mentions the function's
name somewhere; in 186 it never does. 20 of the 48 functions are not named in any test file that reaches them.

## Arms

All arms use `subq-savant-1.4`, `reasoning_effort: high`, `max_tokens: 48000`, the same system prompt, the same
task text and the same JSON schema for the answer. Temperature is fixed by the API. Three runs per arm.

1. **Full corpus.** The 566 files in path order, then the task and two functions. One request per pair of
   functions: 24 requests per run.
2. **Retrieval.** Files are cut into chunks of about 2,800 characters at line ends. BM25 (bm25s, English stop words)
   and dense vectors (`BAAI/bge-small-en-v1.5`) each give 400 candidates; the two lists are merged by reciprocal
   rank fusion (k = 60); the top 300 are reranked with a cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`) on the
   first 1,600 characters of each chunk. Chunks are taken best first until an estimated 112,000 tokens are filled
   and laid out in repository order under their file headings. One function per request: 48 requests per run. The
   query is "Which tests execute the function <qualified name> defined in <file>? calls to <name>". Retrieval has
   no randomness: it is computed once (`results/retrieval.json`) and reused by every run.
3. **Map-reduce.** The files are packed in path order into 19 windows of at most an estimated 100,000 tokens. One
   request per window collects notes ("write down everything in this part that could help ... include facts that
   only become useful when combined with other parts"); one more request answers from the notes alone, which are
   capped at an estimated 112,000 tokens. Run in two settings, because the pilot did not settle which is better
   for it: two functions per pass (24 passes, 480 requests per run) and eight functions per pass (6 passes, 120
   requests per run). The full-corpus arm has to beat both.
4. **No corpus.** The task and the functions with no source at all, two per request. This is a control for what
   the model already knows about networkx, not a competitor.
5. **Full corpus, eight functions per request.** Shown for comparison only (6 requests per run); it takes no part
   in the decision rule.

Every request of arms 2 and 3 must stay at or below 128,000 prompt tokens as reported by the API. The table
reports how many did not.

A request that still fails after eight attempts is recorded as failed and its functions score 0. Nothing is re-asked
because of its content.

## Scoring

For each function: G is the set of test files the arm named, K the key. precision = |G ∩ K| / |G| (0 if G is
empty), recall = |G ∩ K| / |K|, F1 from the two. An answer belongs to a function of the request if its `a_function`
is the function's id as listed; failing that, if it is the part after `::` or the bare function name and exactly
one function of that request fits. A function with no usable answer scores 0.

Headline: for each run, the mean F1 over the 48 functions; reported as the mean over the three runs with the lowest
and highest run. Also reported: precision and recall pooled over pairs, recall split by whether the test file names
the function, F1 by kind of function, requests and prompt tokens per run, every refused or failed attempt, and
two rows that need no model (grep for the name; run every test file).

`python -m testreach.score` computes all of it from `results/raw/`.

## Decision rule

The full-corpus arm (two functions per request) "clearly wins" only if all three hold against retrieval, against
map-reduce with two functions per pass, and against map-reduce with eight functions per pass, separately:

1. its mean F1 over runs is at least 0.10 higher;
2. its worst run is above the other arm's best run;
3. the 95% interval for the difference, from 10,000 bootstrap resamples of the 48 functions (seed 1), excludes zero.

If any of the nine checks fails, the result is reported as "does not clearly win" and the idea is dropped as a
demonstration of long context, whatever else the table shows.

## What was looked at before this was written

The method was piloted on 24 other functions (seed 1, eight per kind), one run per arm. Raw records are in
`pilot/`. None of these functions is among the registered ones.

| pilot, eight functions per request | functions | F1 per function | recall: test names the function | recall: test never names it |
|---|---|---|---|---|
| Full corpus | 24 | 0.84 | 36/46 | 60/89 |
| Map-reduce | 24 | 0.76 | 40/46 | 53/89 |
| Retrieval (stopped by hand after 15 functions to free the machine's CPU) | 15 | 0.79 | 31/36 | 28/66 |
| Full corpus, on the same 15 | 15 | 0.85 | 28/36 | 44/66 |
| No corpus | 24 | 0.52 | 22/46 | 16/89 |

Then, on the first eight pilot functions (the first row repeats the setting of the table above):

| variant, first eight pilot functions | F1 per function | recall: test names the function | recall: test never names it |
|---|---|---|---|
| Full corpus, eight per request (from the table above) | 0.82 | 19/24 | 33/52 |
| Full corpus, `reasoning_effort: max` | no answer: all 48,000 output tokens went to reasoning, 1,158 s | | |
| Full corpus, two per request | 0.92 | 23/24 | 40/52 |
| Map-reduce, eight per request | 0.79 | 24/24 | 31/52 |
| Map-reduce, two per request | 0.66 | 20/24 | 22/52 |
| Retrieval, one per request | 0.71 | 19/24 | 20/52 |

What the pilot changed: the full-corpus arm asks two functions per request instead of eight; map-reduce is run
both ways, since it did better with eight in this small sample; retrieval was already one per request; short
function names are accepted when unambiguous, because one pilot reply used them; the margin in the decision rule
was set at 0.10 after seeing these numbers. These are single runs on eight functions at temperature 1, so each
figure in the second table can move by several points on a repeat.

A size probe (`probe/`) was run first to choose the working range: Savant's lookups and two-step chains on real
text held up to about 2M tokens and weakened at 3.5M, which is why a 1.7M-token repository was chosen.

## Known limits, stated in advance

- networkx is public and the model has seen it. The no-corpus arm measures how much that explains.
- The retrieval arm is a single retrieval step. A system that searches repeatedly, choosing each query from what
  the last one found, was not built and is not ruled out by this experiment.
- The key is what the tests executed on one machine with one set of package versions. The reproduction script
  rebuilds it and reports any registered function whose key differs.
- "Never names it" means the function's name does not occur as a word in the test file. It is a proxy for
  reaching a function through other code, not a call-graph distance.

## Addendum, 12 December 2026, written before the search agent's first registered request

The arms above give the short-context side one retrieval step. A short-context system would not stop there: it would
search, read, and search again. This addendum adds that system as a sixth arm. It was written after the registration
commit and after the registered runs of the other arms had started, and before any registered request of this arm.
Nothing above changes: the registered decision rule is still the one that decides "clearly wins" against retrieval and
map-reduce.

6. **Search agent** (`testreach/agent.py`). The same model and effort, at most 128,000 prompt tokens per request,
   checked against usage like the other short-context arms. One episode per function. In each step Savant gets the
   task, the function, a one-line log of every action it has taken, the notes it wrote in its latest step, and as many
   of its most recent results as fit in an estimated 100,000 tokens. It answers with notes and up to four actions:
   a regular-expression search over every line of every `.py` file, optionally under a path prefix (first 80 matching
   lines, then match counts per file); reading 250 lines of a file; listing the files under a prefix. After 20 steps
   one more request has to answer. Three runs, 48 episodes per run.

Scoring is the scoring rule above. The answer is the list of file paths in the final reply's `d_test_files`; an item
that holds more than one path is split at commas, semicolons and spaces, and only pieces ending in `.py` without `::`
are kept (the pilot showed the agent sometimes writing "7. <function>: a.py; b.py" in a single item).

The same three checks as in the decision rule (mean F1 at least 0.10 higher, worst full-corpus run above the agent's
best run, bootstrap interval excluding zero) are applied to the full-corpus arm against the agent and reported next to
the registered result. If the full-corpus arm does not clearly win against the agent, the README says so in its first
paragraph and makes no claim that a short-context system cannot match it.

### Pilot of the agent, on the first eight pilot functions (one run)

| | F1 per function | precision | recall: test names the function | recall: test never names it | requests | prompt tokens | largest request |
|---|---|---|---|---|---|---|---|
| Search agent, at most 128K per request | 0.98 | 99% | 24/24 | 47/52 | 96 | 3,690,082 | 107,013 |
| Full corpus, two per request (from the pilot table above) | 0.92 | 98% | 23/24 | 40/52 | 4 | 6,927,704 | 1,731,929 |

The agent beat the full-corpus arm on these eight functions. Its records are in `pilot/agent-one-per-episode.jsonl`.
What the pilot changed: the instruction now says `d_test_files` holds one path per item, and the answer is parsed as
described above (the pilot row is scored that way; without the split, two of its eight answers score 0).
