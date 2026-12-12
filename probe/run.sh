#!/usr/bin/env bash
# Runs the whole size probe (needs SUBQ_API_KEY). Resumable: finished requests are skipped.
# 0.5M, 1M, 2M and 3.5M tokens, five runs per cell, on two haystacks: real statutory text and look-alike records.
set -u
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
SIZES=500000,1000000,2000000,3500000
$PY -u run_probe.py run --world natural   --sizes $SIZES --runs 5 --out probe_natural.jsonl
$PY -u run_probe.py run --world synthetic --sizes $SIZES --runs 5 --out probe.jsonl
