#!/usr/bin/env bash
# One command, from a clean clone:   ./reproduce.sh
#
#   1. fetches networkx at the pinned commit
#   2. runs its test suite with per-test coverage in a fresh virtual environment and rebuilds the answer key from that
#   3. checks the rebuilt key against the committed key for every registered function
#   4. re-draws the registered questions from the seed and checks they are the committed ones
#   5. scores the committed raw API records and checks that results/table.md is exactly what comes out
#   6. rebuilds the size-probe tables from their raw records and checks those too
#
# No API key is needed for any of this. To repeat the API calls as well, with your own key:
#   SUBQ_API_KEY=... ./reproduce.sh --live        (writes to results/live/ and scores that instead)
set -euo pipefail
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
mkdir -p .cache

echo "== environment"
[ -d .cache/venv ] || $PY -m venv .cache/venv
.cache/venv/bin/pip -q install -r requirements.txt
[ -d .cache/venv-key ] || $PY -m venv .cache/venv-key
.cache/venv-key/bin/pip -q install -r key/requirements.txt

echo "== corpus"
.cache/venv/bin/python -m testreach.corpus

echo "== answer key from coverage (the networkx test suite, about five minutes)"
( cd .cache/networkx && PYTHONDONTWRITEBYTECODE=1 COVERAGE_FILE="$PWD/../nx.coverage" \
    ../venv-key/bin/python -m pytest networkx --cov=networkx --cov-context=test --cov-report= -q -p no:cacheprovider | tail -1 )
.cache/venv-key/bin/python -m testreach.key .cache/nx.coverage .cache/networkx .cache/key_rebuilt.json
.cache/venv/bin/python -m testreach.check key .cache/key_rebuilt.json

echo "== questions"
.cache/venv/bin/python -m testreach.check questions

if [ "${1:-}" = "--live" ]; then
  echo "== live runs (needs SUBQ_API_KEY)"
  .cache/venv/bin/pip -q install -r requirements-live.txt
  for arm in full rag mapreduce mapreduce8 closed full8 agent; do .cache/venv/bin/python -m testreach.run "$arm" --runs "${RUNS:-3}" --out results/live/raw; done
  .cache/venv/bin/python -m testreach.score results/live/raw results/live
else
  echo "== score the committed raw records"
  if ls results/raw/*.jsonl >/dev/null 2>&1; then
    .cache/venv/bin/python -m testreach.score > /dev/null
    git diff --exit-code -- results/table.md results/scores.json && echo "results/table.md is exactly what the raw records give"
    .cache/venv/bin/python -m testreach.readme --check
  else
    echo "no registered records yet"
  fi
  echo "== size probe tables"
  .cache/venv/bin/python -I probe/report.py --natural > probe/results/table_real_text.md
  .cache/venv/bin/python -I probe/report.py > probe/results/table_synthetic.md
  git diff --exit-code -- probe/results/ && echo "the probe tables are exactly what the probe's raw records give"
fi
