#!/usr/bin/env bash
# Runs every registered arm, three runs each (needs SUBQ_API_KEY). Resumable: finished requests are not repeated.
# The arms share one rate limiter, so they can run side by side.
set -u
cd "$(dirname "$0")"
PY=${PYTHON:-.cache/venv/bin/python}
mkdir -p results/logs
( $PY -u -m testreach.run full && $PY -u -m testreach.run full8 ) > results/logs/full.log 2>&1 &
( nice -n 19 $PY -u -m testreach.run rag ) > results/logs/rag.log 2>&1 &
( $PY -u -m testreach.run mapreduce8 && $PY -u -m testreach.run mapreduce ) > results/logs/mapreduce.log 2>&1 &
$PY -u -m testreach.run closed > results/logs/closed.log 2>&1 &
wait
