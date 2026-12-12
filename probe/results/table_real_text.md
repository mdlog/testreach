## A. Real statutory text: score by context size and task (reasoning effort `high`)

Each cell: mean over independent excerpts (min-max, number of runs). N1/N2 are accuracy; N3/N4 are F1.

| task | 0.5M | 1M | 2M | 3.5M |
|---|---|---|---|---|
| N1 heading lookup | 81% (7%-100%, n=5) | 100% (100%-100%, n=5) | 100% (100%-100%, n=5) | 99% (97%-100%, n=5) |
| N2 two-step citation chain | 96% (90%-100%, n=5) | 90% (85%-95%, n=5) | 96% (90%-100%, n=5) | 75% (60%-80%, n=5) |
| N3 phrase enumeration | 36% (0%-90%, n=5) | 65% (44%-88%, n=5) | 41% (0%-80%, n=5) | 58% (0%-90%, n=5) |
| N4 absence | 80% (0%-100%, n=5) | 60% (0%-100%, n=5) | 98% (96%-100%, n=5) | 76% (0%-100%, n=5) |

## B. Score by position of the evidence (fifths of the text, pooled over runs)

**N1 heading lookup: heading correct**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 24/30 | 24/30 | 25/30 | 24/30 | 25/30 |
| 1M | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 |
| 2M | 30/30 | 30/30 | 30/30 | 30/30 | 30/30 |
| 3.5M | 30/30 | 30/30 | 30/30 | 29/30 | 29/30 |

**N2 two-step chain: heading of the cited section correct (position of the citing section)**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 20/20 | 19/20 | 19/20 | 19/20 | 19/20 |
| 1M | 15/17 | 19/20 | 14/15 | 13/16 | 15/16 |
| 2M | 16/16 | 19/20 | 19/20 | 18/19 | 19/20 |
| 3.5M | 18/20 | 15/20 | 12/20 | 16/20 | 14/20 |

**N3 phrase enumeration: sections containing the phrase that were found (recall)**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 2/15 | 8/26 | 5/10 | 5/19 | 2/19 |
| 1M | 7/14 | 12/17 | 2/22 | 6/12 | 7/10 |
| 2M | 1/9 | 3/18 | 1/12 | 14/26 | 3/9 |
| 3.5M | 22/34 | 1/6 | 5/11 | 2/2 | 0/19 |

**N4 absence: listed numbers that do exist and were correctly left out**

| size | 0-20% | 20-40% | 40-60% | 60-80% | 80-100% |
|---|---|---|---|---|---|
| 0.5M | 30/30 | 30/30 | 30/30 | 25/25 | 25/25 |
| 1M | 30/30 | 30/30 | 30/30 | 25/25 | 25/25 |
| 2M | 30/30 | 30/30 | 29/30 | 25/25 | 25/25 |
| 3.5M | 29/30 | 30/30 | 28/30 | 25/25 | 24/25 |

**Detail (pooled over runs)**

| size | N2 step 1 (which section is cited first) | N2 final | N3 precision | N3 recall | N4 precision | N4 recall |
|---|---|---|---|---|---|---|
| 0.5M | 96/100 | 96/100 | 60% | 28% | 80% | 80% |
| 1M | 76/84 | 76/84 | 100% | 49% | 60% | 60% |
| 2M | 91/95 | 91/95 | 58% | 33% | 98% | 98% |
| 3.5M | 76/100 | 75/100 | 80% | 47% | 74% | 78% |

## C. What the API reported

| size | requests ok/total | prompt_tokens (min-max) | cached_tokens seen | latency s, first request on a corpus (median) | latency s, later requests (median, max) | reasoning tokens (median) | answers that failed to parse |
|---|---|---|---|---|---|---|---|
| 0.5M | 20/20 | 465,275-508,742 | 15/20 (max 508,544) | 34 | 90, 264 | 3,342 | 0 |
| 1M | 20/20 | 930,473-1,008,642 | 15/20 (max 1,008,384) | 63 | 85, 283 | 3,547 | 0 |
| 2M | 20/20 | 1,863,279-2,011,758 | 12/20 (max 2,011,520) | 88 | 220, 679 | 4,756 | 0 |
| 3.5M | 20/20 | 3,336,806-3,393,335 | 10/20 (max 3,393,024) | 153 | 259, 688 | 8,776 | 0 |

**Replies with corrupted text** (letters dropped and underscores inserted inside the headings it copied, e.g. `Taxatio_n of holders of regular i_nterests`): 1 of 40 lookup and chain replies: 0.5M run 2 N1 (scored 7%). They are scored as returned.

**Refused or failed attempts** (each attempt is logged, including retried ones)

| size | HTTP status | count | body or exception (first 160 chars) |
|---|---|---|---|
| 3.5M | 429 | 1 | `{"error":{"message":"Tokens per minute limit exceeded for model 'subq-savant-1.4'","type":"rate_limit_error","code":"rate_limit_exceeded"}}` |
