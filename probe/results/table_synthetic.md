## A. Score by context size and task (reasoning effort `high`)

Each cell: mean over independent archives (min-max, number of runs). T1/T2 are accuracy; T3-T5 are F1.

| task | 0.5M | 1M | 2M | 3.5M |
|---|---|---|---|---|
| T1 lookup | 92% (83%-100%, n=5) | 71% (50%-90%, n=5) | 40% (40%-40%, n=1) | 10% (3%-17%, n=2) |
| T2 two-step chain | 66% (38%-96%, n=5) | 12% (0%-27%, n=5) | 4% (4%-4%, n=1) | 0% (0%-0%, n=1) |
| T3 enumeration | 82% (40%-97%, n=5) | 92% (87%-95%, n=5) | 58% (58%-58%, n=1) | 72% (72%-72%, n=1) |
| T4 absence | 84% (75%-100%, n=5) | 79% (72%-100%, n=5) | 48% (48%-48%, n=1) | 47% (47%-47%, n=1) |
| T5 contradiction | 4% (0%-22%, n=5) | 18% (0%-22%, n=5) | 0% (0%-0%, n=1) | 0% (0%-0%, n=1) |

## B. Score by position of the evidence (fifths of the archive, pooled over runs)

Cells are correct/total. T2 rows use chains whose three records all sit inside one fifth; `spread` chains have their records in three different fifths.

**T1 lookup: access code correct**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 25/30 | 28/30 | 27/30 | 29/30 | 29/30 |
| 1M | 22/30 | 18/30 | 21/30 | 23/30 | 22/30 |
| 2M | 4/6 | 2/6 | 4/6 | 2/6 | 0/6 |
| 3.5M | 1/12 | 0/12 | 1/12 | 0/12 | 4/12 |

**T2 two-step chain: final code correct (records within one fifth)**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 16/20 | 12/20 | 8/20 | 16/20 | 17/20 |
| 1M | 3/20 | 4/20 | 1/20 | 0/20 | 3/20 |
| 2M | 1/4 | 0/4 | 0/4 | 0/4 | 0/4 |
| 3.5M | 0/4 | 0/4 | 0/4 | 0/4 | 0/4 |

**T2 detail: where chains break (all chains, correct/total)**

| size | step 1 (manager) | step 2 (manager's manager) | final code | spread chains final |
|---|---|---|---|---|
| 0.5M | 112/130 | 94/130 | 86/130 | 17/30 |
| 1M | 58/130 | 31/130 | 15/130 | 4/30 |
| 2M | 7/26 | 1/26 | 1/26 | 0/6 |
| 3.5M | 1/26 | 0/26 | 0/26 | 0/6 |

**T3 enumeration: true holders found (recall)**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 15/17 | 13/19 | 15/18 | 14/19 | 11/16 |
| 1M | 21/22 | 18/21 | 16/22 | 19/22 | 17/20 |
| 2M | 2/3 | 0/2 | 1/4 | 1/3 | 3/3 |
| 3.5M | 2/3 | 2/3 | 2/3 | 2/4 | 1/3 |

**T4 absence: listed ids that do have a record and were correctly left out**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 24/30 | 22/30 | 26/30 | 22/25 | 22/25 |
| 1M | 27/30 | 24/30 | 23/30 | 18/25 | 20/25 |
| 2M | 2/6 | 0/6 | 0/6 | 0/5 | 0/5 |
| 3.5M | 1/6 | 0/6 | 0/6 | 0/5 | 0/5 |

**T3-T5 detail (means over runs)**

| size | T3 precision | T3 recall | T3 exact count | T4 precision | T4 recall | T5 precision | T5 recall | T5 recall near/far | T5 agreeing pairs wrongly flagged |
|---|---|---|---|---|---|---|---|---|---|
| 0.5M | 96% | 74% | 0/5 | 74% | 100% | 20% | 2% | 0/20 / 1/20 | 0 |
| 1M | 99% | 85% | 0/5 | 70% | 95% | 80% | 10% | 2/20 / 2/20 | 1 |
| 2M | 78% | 47% | 0/1 | 32% | 100% | 0% | 0% | 0/4 / 0/4 | 0 |
| 3.5M | 100% | 56% | 0/1 | 31% | 100% | 0% | 0% | 0/4 / 0/4 | 0 |

## C. What the API reported

| size | requests ok/total | prompt_tokens (min-max) | cached_tokens seen | latency s, first request on an archive (median) | latency s, later requests (median, max) | reasoning tokens (median) | answers that failed to parse |
|---|---|---|---|---|---|---|---|
| 0.5M | 25/25 | 497,909-499,767 | 19/25 (max 499,456) | 137 | 127, 577 | 7,515 | 1 |
| 1M | 25/25 | 995,613-997,408 | 19/25 (max 997,120) | 213 | 216, 347 | 9,238 | 0 |
| 2M | 5/5 | 1,993,465-1,993,657 | 3/5 (max 1,993,344) | 188 | 119, 192 | 8,668 | 0 |
| 3.5M | 6/6 | 3,485,569-3,487,954 | 6/6 (max 3,487,872) | 284 | 255, 328 | 10,799 | 0 |

**Refused or failed attempts** (each attempt is logged, including retried ones)

| size | HTTP status | count | body or exception (first 160 chars) |
|---|---|---|---|
| 1M | 429 | 1 | `{"error":{"message":"Tokens per minute limit exceeded for model 'subq-savant-1.4'","type":"rate_limit_error","code":"rate_limit_exceeded"}}` |
