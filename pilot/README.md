# Pilot records

Everything that was run before the pre-registration, as it came back from the API. One JSON object per request.
The 24 functions are in `questions.json`; `pilot_functions.json` lists their ids so that the registered draw can
exclude them. The pilot tables in `PREREGISTRATION.md` were computed from these files.

| file | what it is |
|---|---|
| `full-eight-per-request.jsonl` | whole repository, 24 functions in 3 requests |
| `mapreduce-eight-per-request.jsonl` | 19 windows per pass, 3 passes (57 note-taking requests, 3 answering requests) |
| `rag-one-per-request.jsonl` | retrieval arm; stopped by hand after 16 requests, 15 of them usable |
| `closed-eight-per-request.jsonl` | no source at all |
| `full-eight-per-request-effort-max.jsonl` | first 8 functions with `reasoning_effort: max`: the 48,000 output tokens ran out before any answer |
| `full-two-per-request.jsonl` | first 8 functions, two per request |
| `mapreduce-two-per-request.jsonl` | first 8 functions, two per pass (76 note-taking requests, 4 answering requests) |
| `agent-one-per-episode.jsonl` | search agent (addendum), first 8 functions, one episode each: 96 step requests and 8 `episode` records holding the final answers |

The pilot prompts are the registered prompts. The pilot harness numbered some fields differently (`seed`, `tag`
instead of `run`), which is why these files are kept apart from `results/raw/`.
