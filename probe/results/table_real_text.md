## A. Real statutory text: score by context size and task (reasoning effort `high`)

Each cell: mean over independent excerpts (min-max, number of runs). N1/N2 are accuracy; N3/N4 are F1.

| task | 0.5M | 1M | 2M | 3.5M |
|---|---|---|---|---|
| N1 heading lookup | 81% (7%-100%, n=5) | 100% (100%-100%, n=5) | 100% (100%-100%, n=1) | 100% (100%-100%, n=1) |
| N2 two-step citation chain | 96% (90%-100%, n=5) | 90% (85%-95%, n=5) | 90% (90%-90%, n=1) | 60% (60%-60%, n=1) |
| N3 phrase enumeration | 36% (0%-90%, n=5) | 65% (44%-88%, n=5) | 0% (0%-0%, n=1) | 63% (63%-63%, n=1) |
| N4 absence | 80% (0%-100%, n=5) | 60% (0%-100%, n=5) | 96% (96%-96%, n=1) | 100% (100%-100%, n=1) |

## B. Score by position of the evidence (fifths of the text, pooled over runs)

**N1 heading lookup: heading correct**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 24/30 | 24/30 | 25/30 | 24/30 | 25/30 |
| 1M | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 |
| 2M | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| 3.5M | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |

**N2 two-step chain: heading of the cited section correct (position of the citing section)**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 20/20 | 19/20 | 19/20 | 19/20 | 19/20 |
| 1M | 15/17 | 19/20 | 14/15 | 13/16 | 15/16 |
| 2M | 4/4 | 3/4 | 4/4 | 3/4 | 4/4 |
| 3.5M | 3/4 | 1/4 | 4/4 | 3/4 | 1/4 |

**N3 phrase enumeration: sections containing the phrase that were found (recall)**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 2/15 | 8/26 | 5/10 | 5/19 | 2/19 |
| 1M | 7/14 | 12/17 | 2/22 | 6/12 | 7/10 |
| 2M | 0/4 | 0/3 | - | 0/2 | 0/1 |
| 3.5M | 9/18 | 0/3 | 2/3 | - | - |

**N4 absence: listed numbers that do exist and were correctly left out**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 30/30 | 30/30 | 30/30 | 25/25 | 25/25 |
| 1M | 30/30 | 30/30 | 30/30 | 25/25 | 25/25 |
| 2M | 6/6 | 6/6 | 5/6 | 5/5 | 5/5 |
| 3.5M | 6/6 | 6/6 | 6/6 | 5/5 | 5/5 |

**Detail (pooled over runs)**

| size | N2 step 1 (which section is cited first) | N2 final | N3 precision | N3 recall | N4 precision | N4 recall |
|---|---|---|---|---|---|---|
| 0.5M | 96/100 | 96/100 | 60% | 28% | 80% | 80% |
| 1M | 76/84 | 76/84 | 100% | 49% | 60% | 60% |
| 2M | 18/20 | 18/20 | 0% | 0% | 92% | 100% |
| 3.5M | 12/20 | 12/20 | 100% | 46% | 100% | 100% |

## C. What the API reported

| size | requests ok/total | prompt_tokens (min-max) | cached_tokens seen | latency s, first request on a corpus (median) | latency s, later requests (median, max) | reasoning tokens (median) | answers that failed to parse |
|---|---|---|---|---|---|---|---|
| 0.5M | 20/20 | 465,275-508,742 | 15/20 (max 508,544) | 34 | 90, 264 | 3,342 | 0 |
| 1M | 20/20 | 930,473-1,008,642 | 15/20 (max 1,008,384) | 63 | 85, 283 | 3,547 | 0 |
| 2M | 4/4 | 1,906,830-1,906,985 | 3/4 (max 1,906,688) | 71 | 123, 180 | 7,229 | 0 |
| 3.5M | 4/4 | 3,393,180-3,393,335 | 3/4 (max 3,393,024) | 149 | 204, 287 | 14,042 | 0 |

**Replies with corrupted text** (letters dropped and underscores inserted inside the headings it copied, e.g. `Taxatio_n of holders of regular i_nterests`): 1 of 24 lookup and chain replies: 0.5M run 2 N1 (scored 7%). They are scored as returned.

**Refused or failed attempts** (each attempt is logged, including retried ones)

| size | HTTP status | count | body or exception (first 160 chars) |
|---|---|---|---|
| 3.5M | 429 | 1 | `{"error":{"message":"Tokens per minute limit exceeded for model 'subq-savant-1.4'","type":"rate_limit_error","code":"rate_limit_exceeded"}}` |
