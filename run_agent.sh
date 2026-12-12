#!/usr/bin/env bash
# The search-agent arm of the addendum (needs SUBQ_API_KEY). Resumable.
set -u
cd "$(dirname "$0")"
PY=${PYTHON:-.cache/venv/bin/python}
mkdir -p results/logs
$PY -u -m testreach.run agent > results/logs/agent.log 2>&1
