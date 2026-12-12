# testreach

Which test files execute this function? Asked of Savant with the whole of networkx (1.73M tokens) in one request,
and scored against what the test suite actually executed.

**Status: registered, runs in progress.** The questions, the scoring rule and the decision rule are fixed in
[PREREGISTRATION.md](PREREGISTRATION.md). This file will lead with the comparison table once the registered runs
are in; until then the only numbers are the pilot's, in the pre-registration.

## Reproduce

```
./reproduce.sh
```

From a clean clone, with no API key: fetches networkx at the pinned commit, runs its test suite with per-test
coverage, rebuilds the answer key, checks it against the committed key, re-draws the registered questions from the
seed, and re-scores the committed raw API records.

## Layout

| path | what |
|---|---|
| `PREREGISTRATION.md` | corpus, key, questions, arms, scoring rule, decision rule, pilot numbers |
| `testreach/` | the harness: corpus, key builder, question draw, the arms, the scorer |
| `key/` | the answer key from coverage, and the pinned test environment |
| `questions/registered.json` | the 48 registered functions |
| `pilot/` | every request made before registration |
| `probe/` | the size probe that chose the working range, with its raw records |
| `results/raw/` | every registered request as sent and as returned, usage object included |

networkx is BSD-3-Clause; see [NOTICE](NOTICE). This repository's own code is MIT.
